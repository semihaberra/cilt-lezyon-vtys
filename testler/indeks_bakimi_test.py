
import uuid

import numpy as np
import psycopg

from psycopg import sql
from psycopg.conninfo import make_conninfo

from veritabani.depo import Filtre
from veritabani.pgvector_depo import PgvectorDeposu

from veritabani.indeks_bakimi import (
    bakim_durumu,
    vektor_bakimi
)

from testler.pgvector_indeks_test import (
    ortam,
    sql_oku,
    vektor_uret,
    kayitlari_olustur
)


def reddedilmeli(fonksiyon, mesaj):

    try:

        fonksiyon()

    except ValueError:

        print("BASARILI:", mesaj)

    else:

        raise AssertionError(mesaj)


def vektor_kayitlari(con):

    return con.execute("""
        SELECT
            goruntu_id,
            model_id,
            vektor::TEXT

        FROM goruntu_vektoru

        ORDER BY
            goruntu_id,
            model_id
    """).fetchall()


def indeks_sozlugu(indeksler):

    return {
        i["indeks_adi"]: i
        for i in indeksler
    }


def main():

    dsn = make_conninfo(
        host="127.0.0.1",
        port=5433,
        dbname="vtys",
        user=ortam(
            "POSTGRES_USER",
            "postgres"
        ),
        password=ortam(
            "POSTGRES_PASSWORD",
            ""
        ),
        connect_timeout=5
    )

    test_db = (
        "vtys_test_"
        + uuid.uuid4().hex[:8]
    )

    with psycopg.connect(
        dsn,
        autocommit=True
    ) as yonetim:

        yonetim.execute(
            sql.SQL(
                "CREATE DATABASE {}"
            ).format(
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

                rng = np.random.default_rng(42)

                clip = vektor_uret(
                    rng,
                    200
                )

                bio = vektor_uret(
                    rng,
                    200
                )

                kayitlar = list(
                    kayitlari_olustur(
                        clip,
                        bio
                    )
                )

                kimlikler = [
                    k["goruntu_id"]
                    for k in kayitlar
                ]

                depo = PgvectorDeposu(
                    test_dsn,
                    exact_search=True
                )

                assert depo.toplu_yukle(
                    kayitlar
                ) == 200

                print(
                    "BASARILI: Test ortami hazirlandi"
                )

                durum = bakim_durumu(
                    test_dsn
                )

                assert durum["tablo"][
                    "vektor_sayisi"
                ] == 400

                assert durum["tablo"][
                    "goruntu_sayisi"
                ] == 200

                assert durum["indeksler"] == []

                print(
                    "BASARILI: Indekssiz durum raporu"
                )

                sonuc = vektor_bakimi(
                    test_dsn,
                    eszamanli=False
                )

                assert sonuc[
                    "vacuum_analyze"
                ] is True

                assert sonuc[
                    "yeniden_olusturulanlar"
                ] == []

                print(
                    "BASARILI: Indeks yokken VACUUM ANALYZE"
                )

                con.execute("""
                    CREATE INDEX test_hnsw
                    ON goruntu_vektoru
                    USING hnsw (
                        vektor vector_cosine_ops
                    )
                    WITH (
                        m = 16,
                        ef_construction = 64
                    )
                    WHERE model_id = 11
                """)

                con.execute("""
                    CREATE INDEX test_ivfflat
                    ON goruntu_vektoru
                    USING ivfflat (
                        vektor vector_cosine_ops
                    )
                    WITH (lists = 4)
                    WHERE model_id = 22
                """)

                con.execute("""
                    CREATE INDEX test_halfvec
                    ON goruntu_vektoru
                    USING hnsw (
                        (vektor::halfvec(512))
                        halfvec_cosine_ops
                    )
                    WITH (
                        m = 16,
                        ef_construction = 64
                    )
                    WHERE model_id = 11
                """)

                con.execute(
                    "ANALYZE goruntu_vektoru"
                )

                durum = bakim_durumu(
                    test_dsn
                )

                assert len(
                    durum["indeksler"]
                ) == 3

                assert all(
                    i["gecerli"]
                    and i["hazir"]
                    for i in durum["indeksler"]
                )

                print(
                    "BASARILI: HNSW IVFFlat ve halfvec indeksleri"
                )

                guncelleme = con.execute("""
                    UPDATE goruntu_vektoru

                    SET vektor = (
                        SELECT vektor
                        FROM goruntu_vektoru
                        WHERE goruntu_id = %s
                          AND model_id = 11
                    )

                    WHERE model_id = 11
                      AND goruntu_id = ANY(%s)
                """, (
                    kimlikler[0],
                    kimlikler[1:21]
                ))

                assert guncelleme.rowcount == 20

                silme = con.execute("""
                    DELETE FROM goruntu_vektoru
                    WHERE model_id = 11
                      AND goruntu_id = ANY(%s)
                """, (
                    kimlikler[21:41],
                ))

                assert silme.rowcount == 20

                print(
                    "BASARILI: Toplu guncelleme ve silme"
                )

                once_kayitlar = vektor_kayitlari(
                    con
                )

                assert len(once_kayitlar) == 380

                filtre = Filtre()

                sorgu_once = depo.ara(
                    clip[0],
                    "clip",
                    10,
                    filtre
                )

                sonuc = vektor_bakimi(
                    test_dsn,
                    eszamanli=False
                )

                assert len(
                    sonuc["yeniden_olusturulanlar"]
                ) == 3

                assert sonuc[
                    "vacuum_analyze"
                ] is True

                print(
                    "BASARILI: Tum vektor indeksleri yeniden olusturuldu"
                )

                once = indeks_sozlugu(
                    sonuc["once"]["indeksler"]
                )

                sonra = indeks_sozlugu(
                    sonuc["sonra"]["indeksler"]
                )

                assert set(once) == set(sonra)

                assert all(
                    i["gecerli"]
                    and i["hazir"]
                    for i in sonra.values()
                )

                print(
                    "BASARILI: Indeks adlari ve gecerlilik korundu"
                )

                for ad in once:

                    assert (
                        once[ad]["dosya_kimligi"]
                        != sonra[ad]["dosya_kimligi"]
                    )

                print(
                    "BASARILI: Fiziksel indeksler yeniden olusturuldu"
                )

                assert sonuc["once"]["tablo"][
                    "vektor_sayisi"
                ] == 380

                assert sonuc["sonra"]["tablo"][
                    "vektor_sayisi"
                ] == 380

                assert vektor_kayitlari(
                    con
                ) == once_kayitlar

                print(
                    "BASARILI: Vektorler bakim sirasinda degismedi"
                )

                assert con.execute("""
                    SELECT COUNT(*)
                    FROM goruntu
                """).fetchone()[0] == 200

                assert con.execute("""
                    SELECT COUNT(*)
                    FROM goruntu_vektoru
                    WHERE model_id = 11
                """).fetchone()[0] == 180

                assert con.execute("""
                    SELECT COUNT(*)
                    FROM goruntu_vektoru
                    WHERE model_id = 22
                """).fetchone()[0] == 200

                print(
                    "BASARILI: Iliskisel veriler ve model sayilari korundu"
                )

                sorgu_sonra = depo.ara(
                    clip[0],
                    "clip",
                    10,
                    filtre
                )

                assert sorgu_once == sorgu_sonra

                print(
                    "BASARILI: Bakim oncesi ve sonrasi arama uyumu"
                )

                assert sonuc[
                    "toplam_sure_s"
                ] >= 0

                assert sonuc[
                    "vacuum_suresi_s"
                ] >= 0

                print(
                    "BASARILI: Bakim sureleri raporlandi"
                )

                print("\nIndeks boyutlari:")

                for ad in once:

                    print(
                        f"{ad}: "
                        f"{once[ad]['boyut_bayt']} "
                        f"-> "
                        f"{sonra[ad]['boyut_bayt']} bayt"
                    )

                print(
                    f"VACUUM ANALYZE: "
                    f"{sonuc['vacuum_suresi_s']:.3f} saniye"
                )

                print(
                    f"Toplam bakim: "
                    f"{sonuc['toplam_sure_s']:.3f} saniye"
                )

                eszamanli_sonuc = vektor_bakimi(
                    test_dsn,
                    eszamanli=True
                )

                assert eszamanli_sonuc[
                    "eszamanli"
                ] is True

                assert len(
                    eszamanli_sonuc[
                        "yeniden_olusturulanlar"
                    ]
                ) == 3

                assert eszamanli_sonuc[
                    "vacuum_analyze"
                ] is True

                print(
                    "BASARILI: REINDEX CONCURRENTLY"
                )

                assert vektor_kayitlari(
                    con
                ) == once_kayitlar

                print(
                    "BASARILI: Eszamanli bakimda veri butunlugu"
                )

                son_durum = bakim_durumu(
                    test_dsn
                )

                assert len(
                    son_durum["indeksler"]
                ) == 3

                assert all(
                    i["gecerli"]
                    and i["hazir"]
                    for i in son_durum["indeksler"]
                )

                assert depo.ara(
                    clip[0],
                    "clip",
                    10,
                    filtre
                ) == sorgu_once

                print(
                    "BASARILI: Eszamanli bakim sonrasi arama"
                )

                reddedilmeli(
                    lambda: vektor_bakimi(
                        test_dsn,
                        eszamanli=1
                    ),
                    "Gecersiz bakim parametresi reddedildi"
                )

                reddedilmeli(
                    lambda: vektor_bakimi(""),
                    "Bos baglanti bilgisi reddedildi"
                )

                assert depo.say() == 200

                assert len(
                    vektor_kayitlari(con)
                ) == 380

                print(
                    "BASARILI: Nihai veri butunlugu kontrolu"
                )

                print(
                    "\nTUM INDEKS BAKIM TESTLERI BASARILI"
                )

        finally:

            yonetim.execute(
                sql.SQL(
                    "DROP DATABASE {}"
                ).format(
                    sql.Identifier(test_db)
                )
            )

            print(
                "Gecici test veritabani silindi."
            )


if __name__ == "__main__":
    main()
