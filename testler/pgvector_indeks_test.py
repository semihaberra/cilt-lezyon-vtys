
import subprocess
import uuid

from pathlib import Path

import numpy as np
import psycopg

from psycopg import sql
from psycopg.conninfo import make_conninfo
from pgvector.psycopg import register_vector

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


def sql_oku(dosya):

    return subprocess.check_output(
        [
            "git",
            "show",
            "nehir/erd:veritabani/pgvector/" + dosya
        ],
        encoding="utf-8"
    )


def reddedilmeli(fonksiyon, mesaj):

    try:

        fonksiyon()

    except psycopg.Error:

        print("BASARILI:", mesaj)

    else:

        raise AssertionError(mesaj)


def vektor_uret(rng, sayi):

    vektorler = rng.normal(
        size=(sayi, 512)
    ).astype(np.float32)

    vektorler /= np.linalg.norm(
        vektorler,
        axis=1,
        keepdims=True
    )

    return vektorler


def kayitlari_olustur(clip, biomedclip):

    for i in range(len(clip)):

        yield {
            "goruntu_id": f"G{i:06d}",
            "lezyon_id": f"L{i:06d}",
            "hasta_id": None,
            "veri_seti": "ham10000",
            "yas": 30 + i % 50,
            "cinsiyet_kod": (
                "male" if i % 2 == 0 else "female"
            ),
            "teshis_kod": "nevus",
            "teshis": "nevüs",
            "bolge_kod": "torso",
            "bolge": "gövde",
            "dosya_yolu": f"test/G{i:06d}.jpg",
            "dosya_var": True,
            "kotu_huylu": False,
            "kopya_mi": False,
            "kopya_asil_id": None,
            "vektorler": {
                "clip": clip[i],
                "biomedclip": biomedclip[i]
            }
        }


def indeks_testi(
    con,
    model,
    model_id,
    tur,
    q
):

    indeks_adi = con.execute("""
        SELECT public.vektor_indeksi_olustur(
            %s, %s, %s, %s, %s
        )
    """, (
        model,
        tur,
        16,
        64,
        4
    )).fetchone()[0]

    beklenen = {
        "hnsw": f"hnsw_model_{model_id}",
        "ivfflat": f"ivfflat_model_{model_id}",
        "halfvec": f"hnsw_halfvec_model_{model_id}"
    }[tur]

    assert indeks_adi == beklenen

    print(
        f"\nBASARILI: {model} {tur} indeksi olusturuldu"
    )

    indeksler = con.execute("""
        SELECT *
        FROM public.vektor_indekslerini_listele()
    """).fetchall()

    indeks = next(
        i for i in indeksler
        if i[0] == indeks_adi
    )

    beklenen_tur = (
        "ivfflat"
        if tur == "ivfflat"
        else "hnsw"
    )

    assert indeks[1] == beklenen_tur
    assert indeks[2] > 0

    print("Indeks adi:", indeks[0])
    print("Indeks turu:", indeks[1])
    print("Indeks boyutu:", indeks[3])
    print("Indeks tanimi:", indeks[4])

    print(
        f"BASARILI: {model} {tur} indeks bilgileri"
    )

    if tur == "halfvec":

        sorgu = """
            SELECT
                goruntu_id,
                model_id,
                1 - (
                    vektor::halfvec(512)
                    <=> %s::halfvec(512)
                ) AS benzerlik

            FROM public.goruntu_vektoru

            WHERE model_id = %s

            ORDER BY
                vektor::halfvec(512)
                <=> %s::halfvec(512)

            LIMIT 10
        """

    else:

        sorgu = """
            SELECT
                goruntu_id,
                model_id,
                1 - (
                    vektor <=> %s
                ) AS benzerlik

            FROM public.goruntu_vektoru

            WHERE model_id = %s

            ORDER BY vektor <=> %s

            LIMIT 10
        """

    parametreler = (
        q,
        model_id,
        q
    )

    con.execute("SET enable_seqscan = off")
    con.execute("SET enable_bitmapscan = off")
    con.execute("SET enable_sort = off")

    if tur == "ivfflat":

        con.execute("SET ivfflat.probes = 2")

    else:

        con.execute("SET hnsw.ef_search = 40")

    try:

        plan = con.execute(
            "EXPLAIN (ANALYZE, BUFFERS) " + sorgu,
            parametreler,
            prepare=False
        ).fetchall()

        plan_metni = "\n".join(
            satir[0]
            for satir in plan
        )

        assert indeks_adi in plan_metni

        print(plan_metni)

        print(
            f"BASARILI: {model} {tur} EXPLAIN ANALYZE"
        )

        sonuclar = con.execute(
            sorgu,
            parametreler,
            prepare=False
        ).fetchall()

        assert len(sonuclar) == 10

        assert all(
            s[1] == model_id
            for s in sonuclar
        )

        assert all(
            np.isfinite(s[2])
            for s in sonuclar
        )

        print(
            f"BASARILI: {model} {tur} indeksli arama"
        )

    finally:

        con.execute("RESET enable_seqscan")
        con.execute("RESET enable_bitmapscan")
        con.execute("RESET enable_sort")

        if tur == "ivfflat":

            con.execute("RESET ivfflat.probes")

        else:

            con.execute("RESET hnsw.ef_search")

    silindi = con.execute("""
        SELECT public.vektor_indeksi_sil(
            %s, %s
        )
    """, (
        model,
        tur
    )).fetchone()[0]

    assert silindi is True

    kalan = con.execute("""
        SELECT COUNT(*)
        FROM public.vektor_indekslerini_listele()
        WHERE indeks_adi = %s
    """, (
        indeks_adi,
    )).fetchone()[0]

    assert kalan == 0

    print(
        f"BASARILI: {model} {tur} indeksi silindi"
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

    indeks_sql = Path(
        "veritabani/pgvector/010_vektor_indeksleri.sql"
    ).read_text(
        encoding="utf-8-sig"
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

                con.execute(
                    "CREATE EXTENSION vector"
                )

                register_vector(con)

                con.execute(
                    sql_oku("002_tablolar.sql")
                )

                con.execute(
                    sql_oku("003_kisitlar.sql")
                )

                con.execute("""
                    INSERT INTO model (
                        model_id,
                        ad,
                        surum,
                        vektor_boyutu
                    )
                    VALUES
                        (11, 'clip', 'test', 512),
                        (22, 'biomedclip', 'test', 512)
                """)

                con.execute(indeks_sql)

                print(
                    "BASARILI: Indeks fonksiyonlari kuruldu"
                )

                reddedilmeli(
                    lambda: con.execute("""
                        SELECT public.vektor_indeksi_olustur(
                            'clip', 'hnsw'
                        )
                    """),
                    "Bos model icin indeks olusturma engellendi"
                )

                rng = np.random.default_rng(42)

                clip = vektor_uret(
                    rng,
                    1000
                )

                biomedclip = vektor_uret(
                    rng,
                    1000
                )

                depo = PgvectorDeposu(
                    test_dsn
                )

                yuklenen = depo.toplu_yukle(
                    kayitlari_olustur(
                        clip,
                        biomedclip
                    )
                )

                assert yuklenen == 1000
                assert depo.say() == 1000

                sayi = con.execute("""
                    SELECT COUNT(*)
                    FROM goruntu_vektoru
                """).fetchone()[0]

                assert sayi == 2000

                print(
                    "BASARILI: 1000 goruntu ve 2000 vektor yuklendi"
                )

                con.execute("VACUUM ANALYZE")

                print(
                    "BASARILI: VACUUM ANALYZE"
                )

                for model, model_id, q in [
                    ("clip", 11, clip[0]),
                    ("biomedclip", 22, biomedclip[0])
                ]:

                    for tur in (
                        "hnsw",
                        "ivfflat",
                        "halfvec"
                    ):

                        indeks_testi(
                            con,
                            model,
                            model_id,
                            tur,
                            q
                        )

                reddedilmeli(
                    lambda: con.execute("""
                        SELECT public.vektor_indeksi_olustur(
                            'gecersiz', 'hnsw'
                        )
                    """),
                    "Gecersiz model reddedildi"
                )

                reddedilmeli(
                    lambda: con.execute("""
                        SELECT public.vektor_indeksi_olustur(
                            'clip', 'gecersiz'
                        )
                    """),
                    "Gecersiz indeks turu reddedildi"
                )

                reddedilmeli(
                    lambda: con.execute("""
                        SELECT public.vektor_indeksi_olustur(
                            'clip', 'hnsw', 1, 64
                        )
                    """),
                    "Gecersiz m parametresi reddedildi"
                )

                reddedilmeli(
                    lambda: con.execute("""
                        SELECT public.vektor_indeksi_olustur(
                            'clip', 'hnsw', 16, 10
                        )
                    """),
                    "Gecersiz ef_construction reddedildi"
                )

                reddedilmeli(
                    lambda: con.execute("""
                        SELECT public.vektor_indeksi_olustur(
                            'clip', 'ivfflat', 16, 64, 0
                        )
                    """),
                    "Gecersiz lists parametresi reddedildi"
                )

                reddedilmeli(
                    lambda: con.execute("""
                        SELECT public.vektor_indeksi_olustur(
                            'clip', 'ivfflat', 16, 64, 2000
                        )
                    """),
                    "Vektor sayisini asan lists reddedildi"
                )

                silindi = con.execute("""
                    SELECT public.vektor_indeksi_sil(
                        'clip', 'hnsw'
                    )
                """).fetchone()[0]

                assert silindi is False

                print(
                    "BASARILI: Olmayan indeksin silme kontrolu"
                )

                kalan = con.execute("""
                    SELECT COUNT(*)
                    FROM public.vektor_indekslerini_listele()
                """).fetchone()[0]

                assert kalan == 0

                print(
                    "BASARILI: Tum deneme indeksleri silindi"
                )

                assert depo.say() == 1000

                sayi = con.execute("""
                    SELECT COUNT(*)
                    FROM goruntu_vektoru
                """).fetchone()[0]

                assert sayi == 2000

                print(
                    "BASARILI: Indeks silme veri kaybina yol acmadi"
                )

                print(
                    "\nTUM VEKTOR INDEKS TESTLERI BASARILI"
                )

        finally:

            yonetim.execute(
                sql.SQL("DROP DATABASE {}").format(
                    sql.Identifier(test_db)
                )
            )

            print(
                "Gecici test veritabani silindi."
            )


if __name__ == "__main__":
    main()
