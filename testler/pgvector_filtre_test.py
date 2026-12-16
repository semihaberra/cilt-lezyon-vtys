
import subprocess
import uuid

import numpy as np
import psycopg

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

    return (
        sonuc.stdout.strip()
        if sonuc.returncode == 0
        else varsayilan
    )


def main():

    dsn = make_conninfo(
        host="127.0.0.1",
        port=5433,
        dbname="vtys",
        user=ortam("POSTGRES_USER", "postgres"),
        password=ortam("POSTGRES_PASSWORD", ""),
        connect_timeout=5
    )

    test_db = "vtys_test_" + uuid.uuid4().hex[:8]

    with psycopg.connect(
        dsn,
        autocommit=True
    ) as yonetim:

        yonetim.execute(
            sql.SQL("CREATE DATABASE {}").format(
                sql.Identifier(test_db)
            )
        )

        try:

            test_dsn = make_conninfo(
                dsn,
                dbname=test_db
            )

            with psycopg.connect(
                test_dsn,
                autocommit=True
            ) as con:

                con.execute("CREATE EXTENSION vector")

                for dosya in (
                    "002_tablolar.sql",
                    "003_kisitlar.sql"
                ):

                    betik = subprocess.check_output(
                        [
                            "git", "show",
                            "nehir/erd:veritabani/pgvector/" + dosya
                        ],
                        encoding="utf-8"
                    )

                    con.execute(betik)

                con.execute("""
                    INSERT INTO model (
                        ad,
                        surum,
                        vektor_boyutu
                    )
                    VALUES
                        ('clip', 'test', 512),
                        ('biomedclip', 'test', 512)
                """)

            depo = PgvectorDeposu(test_dsn)

            q = np.zeros(
                512,
                dtype=np.float32
            )

            q[0] = 1

            def kayit(
                gid,
                lid,
                teshis_kod,
                teshis,
                cinsiyet,
                bolge_kod,
                bolge,
                kopya=False,
                asil=None
            ):

                return {
                    "goruntu_id": gid,
                    "lezyon_id": lid,
                    "hasta_id": "H" + lid,
                    "veri_seti": "isic2020",
                    "yas": 30,
                    "cinsiyet_kod": cinsiyet,
                    "teshis_kod": teshis_kod,
                    "teshis": teshis,
                    "bolge_kod": bolge_kod,
                    "bolge": bolge,
                    "dosya_yolu": gid + ".jpg",
                    "dosya_var": True,
                    "kotu_huylu": False,
                    "kopya_mi": kopya,
                    "kopya_asil_id": asil,
                    "vektorler": {
                        "clip": q,
                        "biomedclip": q
                    }
                }

            depo.toplu_yukle([
                kayit(
                    "G1",
                    "L1",
                    "nevus",
                    "nevüs",
                    "female",
                    "torso",
                    "gövde"
                ),

                kayit(
                    "G2",
                    "L2",
                    "unknown",
                    "bilinmiyor",
                    "male",
                    None,
                    None
                ),

                kayit(
                    "G3",
                    "L3",
                    "dermatofibroma",
                    "dermatofibrom",
                    None,
                    "head/neck",
                    "baş / boyun",
                    True,
                    "G1"
                )
            ])

            for model in ("clip", "biomedclip"):

                for ara in (
                    depo.ara,
                    depo.gruplu_ara
                ):

                    assert {
                        s.goruntu_id
                        for s in ara(
                            q,
                            model,
                            10,
                            Filtre()
                        )
                    } == {"G1", "G2"}

                    assert {
                        s.goruntu_id
                        for s in ara(
                            q,
                            model,
                            10,
                            Filtre(yalniz_bilinen=True)
                        )
                    } == {"G1"}

            print(
                "BASARILI: Iki modelde normal ve "
                "gruplu bilinen teshis filtresi"
            )

            assert depo.ara(
                q,
                "clip",
                10,
                Filtre(
                    yalniz_bilinen=True,
                    teshisler=["unknown"]
                )
            ) == []

            assert {
                s.goruntu_id
                for s in depo.ara(
                    q,
                    "clip",
                    10,
                    Filtre(
                        yalniz_bilinen=True,
                        teshisler=["nevus"]
                    )
                )
            } == {"G1"}

            assert {
                s.goruntu_id
                for s in depo.ara(
                    q,
                    "clip",
                    10,
                    Filtre(
                        teshisler=["unknown"]
                    )
                )
            } == {"G2"}

            print(
                "BASARILI: Teshis filtrelerinin "
                "birlikte kullanimi"
            )

            assert depo.secenekler(
                "cinsiyet_kod",
                "cinsiyet"
            ) == {
                "male": "erkek",
                "female": "kadın"
            }

            assert depo.secenekler(
                "bolge_kod",
                "bolge"
            ) == {
                "torso": "gövde"
            }

            assert depo.secenekler(
                "teshis_kod",
                "teshis"
            ) == {
                "nevus": "nevüs",
                "unknown": "bilinmiyor"
            }

            print(
                "BASARILI: Cinsiyet, bolge "
                "ve teshis secenekleri"
            )

            sonuc = depo.ara(
                q,
                "clip",
                10,
                Filtre(cinsiyet="kadın")
            )

            assert len(sonuc) == 1
            assert sonuc[0].cinsiyet == "kadın"

            print(
                "BASARILI: Turkce cinsiyet "
                "filtresi ve gosterimi"
            )

            depo.kopyalari_dahil = True

            assert "dermatofibroma" in depo.secenekler(
                "teshis_kod",
                "teshis"
            )

            assert "head/neck" in depo.secenekler(
                "bolge_kod",
                "bolge"
            )

            print("BASARILI: Kopya secenekleri tercihi")

            try:

                depo.secenekler(
                    "gecersiz",
                    "teshis"
                )

            except ValueError:

                print(
                    "BASARILI: Gecersiz secenek reddedildi"
                )

            else:

                raise AssertionError(
                    "Gecersiz secenek kabul edildi"
                )

            print("\nTUM FILTRE TESTLERI BASARILI")

        finally:

            yonetim.execute(
                sql.SQL("DROP DATABASE {}").format(
                    sql.Identifier(test_db)
                )
            )

            print("Gecici test veritabani silindi.")


if __name__ == "__main__":
    main()
