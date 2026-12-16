
import subprocess
import uuid
import psycopg
import numpy as np

from psycopg import sql
from psycopg.conninfo import make_conninfo
from veritabani.depo import Filtre
from veritabani.pgvector_depo import PgvectorDeposu


def ortam(anahtar, varsayilan=None):
    sonuc = subprocess.run(
        ["docker", "exec", "vtys_postgres", "printenv", anahtar],
        capture_output=True,
        text=True
    )
    return sonuc.stdout.strip() if sonuc.returncode == 0 else varsayilan


dsn = make_conninfo(
    host="127.0.0.1",
    port=5433,
    dbname="vtys",
    user=ortam("POSTGRES_USER", "postgres"),
    password=ortam("POSTGRES_PASSWORD", ""),
    connect_timeout=5
)

test_db = "vtys_test_" + uuid.uuid4().hex[:8]

with psycopg.connect(dsn, autocommit=True) as yonetim:

    yonetim.execute(
        sql.SQL("CREATE DATABASE {}").format(
            sql.Identifier(test_db)
        )
    )

    try:
        test_dsn = make_conninfo(dsn, dbname=test_db)

        with psycopg.connect(test_dsn, autocommit=True) as con:

            con.execute("CREATE EXTENSION vector")

            for dosya in ["002_tablolar.sql", "003_kisitlar.sql"]:
                betik = subprocess.check_output(
                    [
                        "git", "show",
                        "nehir/erd:veritabani/pgvector/" + dosya
                    ],
                    encoding="utf-8"
                )
                con.execute(betik)

            con.execute("""
                INSERT INTO model (ad, surum, vektor_boyutu)
                VALUES
                    ('clip', 'test', 512),
                    ('biomedclip', 'test', 512)
            """)

        depo = PgvectorDeposu(test_dsn)

        q = np.zeros(512, dtype=np.float32)
        q[0] = 1.0

        v2 = np.zeros(512, dtype=np.float32)
        v2[0] = 0.8
        v2[1] = 0.6

        def kayit(gid, lid, hid, yas, vektor,
                  kopya=False, asil=None):

            return {
                "goruntu_id": gid,
                "lezyon_id": lid,
                "hasta_id": hid,
                "veri_seti": "isic2020",
                "yas": yas,
                "cinsiyet_kod": "female",
                "teshis_kod": "nevus",
                "teshis": "nevus",
                "bolge_kod": "torso",
                "bolge": "govde",
                "dosya_yolu": gid + ".jpg",
                "dosya_var": True,
                "kotu_huylu": False,
                "kopya_mi": kopya,
                "kopya_asil_id": asil,
                "vektorler": {
                    "clip": vektor,
                    "biomedclip": vektor
                }
            }

        kayitlar = [
            kayit("G1", "L1", "H1", 30, q),
            kayit("G2", "L1", "H1", 30, v2),
            kayit("G3", "L2", "H2", 60, v2),
            kayit("G4", "L1", "H1", 30, q, True, "G1")
        ]

        assert depo.toplu_yukle(kayitlar) == 4

        print("BASARILI: Toplu yukleme")

        assert depo.say() == 3
        assert depo.say(True) == 4

        print("BASARILI: Goruntu sayma")

        sonuclar = depo.ara(
            q, "clip", 10, Filtre()
        )

        assert len(sonuclar) == 3
        assert sonuclar[0].goruntu_id == "G1"
        assert all(
            s.goruntu_id != "G4"
            for s in sonuclar
        )

        print("BASARILI: Normal arama ve kopya kontrolu")

        sonuclar = depo.gruplu_ara(
            q, "clip", 10, Filtre()
        )

        assert len(sonuclar) == 2
        assert len(
            {s.lezyon_id for s in sonuclar}
        ) == 2

        print("BASARILI: Gruplu arama")

        sonuclar = depo.ara(
            q, "clip", 10,
            Filtre(yas_min=40)
        )

        assert len(sonuclar) == 1
        assert sonuclar[0].goruntu_id == "G3"

        print("BASARILI: Yas filtresi")

        sonuclar = depo.ara(
            q, "clip", 10,
            Filtre(cinsiyet="female")
        )

        assert len(sonuclar) == 3

        print("BASARILI: Cinsiyet filtresi")

        sonuclar = depo.ara(
            q, "clip", 10,
            Filtre(
                bolge="torso",
                teshisler=["nevus"]
            )
        )

        assert len(sonuclar) == 3

        print("BASARILI: Bolge ve teshis filtreleri")

        sonuclar = depo.ara(
            q, "clip", 10,
            Filtre(haric_lezyon="L1")
        )

        assert len(sonuclar) == 1
        assert sonuclar[0].goruntu_id == "G3"

        print("BASARILI: Lezyon haric tutma")

        sonuclar = depo.ara(
            q, "clip", 10,
            Filtre(haric_hasta="H1")
        )

        assert len(sonuclar) == 1
        assert sonuclar[0].goruntu_id == "G3"

        print("BASARILI: Hasta haric tutma")

        sonuclar = depo.ara(
            q, "clip", 10,
            Filtre(min_benzerlik=0.9)
        )

        assert len(sonuclar) == 1
        assert sonuclar[0].goruntu_id == "G1"

        print("BASARILI: Minimum benzerlik filtresi")

        sonuclar = depo.ara(
            q, "biomedclip", 10, Filtre()
        )

        assert len(sonuclar) == 3

        print("BASARILI: BiomedCLIP model secimi")

        depo.toplu_yukle(kayitlar)

        assert depo.say(True) == 4

        print("BASARILI: Tekrar yukleme")

        try:

            depo.toplu_yukle([
                kayit(
                    "G5", "L3", "H3",
                    45, q, True, "YOK"
                )
            ])

        except ValueError:

            with depo._baglan() as con:
                with con.cursor() as cur:

                    cur.execute("""
                        SELECT COUNT(*) AS sayi
                        FROM goruntu
                        WHERE goruntu_id = 'G5'
                    """)

                    assert cur.fetchone()["sayi"] == 0

            assert depo.say(True) == 4

            print("BASARILI: Rollback")

        else:
            raise AssertionError(
                "Rollback testi basarisiz"
            )

        print("\nTUM TESTLER BASARILI")

    finally:

        yonetim.execute(
            sql.SQL("DROP DATABASE {}").format(
                sql.Identifier(test_db)
            )
        )

        print("Gecici test veritabani silindi.")
