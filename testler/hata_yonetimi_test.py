
import uuid

import psycopg

from psycopg import sql, errors
from psycopg.conninfo import make_conninfo

from veritabani.hata_yonetimi import (
    VeritabaniHatasi,
    guvenli_calistir,
    hata_kaydet,
    hata_kodu_al,
    baglanti_hatasi_mi
)

from testler.pgvector_indeks_test import (
    ortam,
    sql_oku
)


def hata_bekle(
    fonksiyon,
    kod,
    deneme_sayisi
):

    try:

        fonksiyon()

    except VeritabaniHatasi as hata:

        assert hata.hata_kodu == kod

        assert (
            hata.deneme_sayisi
            == deneme_sayisi
        )

        assert str(hata)

        return hata

    raise AssertionError(
        "Beklenen hata olusmadi."
    )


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
                    CREATE TABLE test_ana (
                        id INTEGER PRIMARY KEY,
                        ad TEXT NOT NULL UNIQUE,
                        yas INTEGER CHECK (
                            yas BETWEEN 0 AND 120
                        )
                    )
                """)

                con.execute("""
                    CREATE TABLE test_alt (
                        id INTEGER PRIMARY KEY,
                        ana_id INTEGER NOT NULL
                            REFERENCES test_ana(id)
                    )
                """)

                con.execute("""
                    INSERT INTO test_ana
                    VALUES (1, 'ilk', 30)
                """)

                hekim_id = con.execute("""
                    INSERT INTO kullanici (
                        ad_soyad,
                        eposta,
                        sifre_ozeti,
                        rol,
                        aktif_mi,
                        olusturma_zamani
                    )
                    VALUES (
                        'Test Hekim',
                        'test@test.local',
                        'test',
                        'hekim',
                        TRUE,
                        NOW()
                    )
                    RETURNING kullanici_id
                """).fetchone()[0]

                print(
                    "BASARILI: Test ortami hazirlandi"
                )

                def kayit_sayisi():

                    return con.execute("""
                        SELECT COUNT(*)
                        FROM hata_kaydi
                    """).fetchone()[0]

                def sql_calistir(sorgu):

                    with psycopg.connect(
                        test_dsn
                    ) as baglanti:

                        baglanti.execute(sorgu)

                def calistir(
                    islem,
                    ad,
                    tekrar=False,
                    bekleme=None
                ):

                    return guvenli_calistir(
                        islem,
                        ad,
                        kullanici_id=hekim_id,
                        hata_dsn=test_dsn,
                        tekrar_guvenli=tekrar,
                        bekle=(
                            bekleme
                            if bekleme is not None
                            else lambda _: None
                        )
                    )

                assert calistir(
                    lambda: 42,
                    "basarili_islem"
                ) == 42

                assert kayit_sayisi() == 0

                print(
                    "BASARILI: Basarili islem sonucu"
                )

                hatali_sorgular = [
                    (
                        "INSERT INTO test_ana "
                        "VALUES (1, 'ikinci', 30)",
                        "23505",
                        "unique_hatasi"
                    ),
                    (
                        "INSERT INTO test_alt "
                        "VALUES (1, 999)",
                        "23503",
                        "foreign_key_hatasi"
                    ),
                    (
                        "INSERT INTO test_ana "
                        "VALUES (2, 'ikinci', 150)",
                        "23514",
                        "check_hatasi"
                    ),
                    (
                        "INSERT INTO test_ana "
                        "VALUES (2, NULL, 30)",
                        "23502",
                        "not_null_hatasi"
                    ),
                    (
                        "SELECT 'abc'::INTEGER",
                        "22P02",
                        "veri_bicimi_hatasi"
                    )
                ]

                for sorgu, kod, ad in hatali_sorgular:

                    onceki = kayit_sayisi()

                    beklemeler = []

                    hata = hata_bekle(
                        lambda: calistir(
                            lambda: sql_calistir(
                                sorgu
                            ),
                            ad,
                            tekrar=True,
                            bekleme=beklemeler.append
                        ),
                        kod,
                        1
                    )

                    assert hata.kaydedildi is True

                    assert beklemeler == []

                    assert (
                        kayit_sayisi()
                        == onceki + 1
                    )

                    kayit = con.execute("""
                        SELECT
                            islem_adi,
                            kaynak_veritabani,
                            hata_kodu,
                            mesaj,
                            kullanici_id
                        FROM hata_kaydi
                        ORDER BY hata_id DESC
                        LIMIT 1
                    """).fetchone()

                    assert kayit[0] == ad

                    assert kayit[1] == (
                        "postgresql"
                    )

                    assert kayit[2] == kod

                    assert str(hata) in kayit[3]

                    assert kayit[4] == hekim_id

                    print(
                        f"BASARILI: {ad} "
                        f"SQLSTATE={kod}"
                    )

                print(
                    "BASARILI: Kisit ihlallerinde "
                    "yeniden deneme yapilmadi"
                )

                denemeler = []
                beklemeler = []

                def gecici_baglanti_hatasi():

                    denemeler.append(1)

                    if len(denemeler) < 3:

                        raise psycopg.OperationalError(
                            "Test baglanti kesintisi"
                        )

                    return "baglandi"

                onceki = kayit_sayisi()

                sonuc = calistir(
                    gecici_baglanti_hatasi,
                    "gecici_baglanti",
                    tekrar=True,
                    bekleme=beklemeler.append
                )

                assert sonuc == "baglandi"

                assert len(denemeler) == 3

                assert beklemeler == [1, 2]

                assert (
                    kayit_sayisi()
                    == onceki + 2
                )

                print(
                    "BASARILI: Ucuncu denemede "
                    "basarili baglanti"
                )

                print(
                    "BASARILI: Artan bekleme "
                    "sureleri 1 ve 2 saniye"
                )

                denemeler.clear()
                beklemeler.clear()

                def kalici_baglanti_hatasi():

                    denemeler.append(1)

                    raise psycopg.OperationalError(
                        "Test baglanti kesintisi"
                    )

                onceki = kayit_sayisi()

                hata = hata_bekle(
                    lambda: calistir(
                        kalici_baglanti_hatasi,
                        "kalici_baglanti",
                        tekrar=True,
                        bekleme=beklemeler.append
                    ),
                    "08000",
                    3
                )

                assert len(denemeler) == 3

                assert beklemeler == [1, 2]

                assert hata.kaydedildi

                assert (
                    kayit_sayisi()
                    == onceki + 3
                )

                print(
                    "BASARILI: En fazla uc deneme"
                )

                denemeler.clear()
                beklemeler.clear()

                hata = hata_bekle(
                    lambda: calistir(
                        kalici_baglanti_hatasi,
                        "yazma_islemi",
                        tekrar=False,
                        bekleme=beklemeler.append
                    ),
                    "08000",
                    1
                )

                assert len(denemeler) == 1

                assert beklemeler == []

                assert (
                    "kontrol etmeden"
                    in str(hata)
                )

                print(
                    "BASARILI: Riskli yazma "
                    "islemi tekrar edilmedi"
                )

                def rollback_islemi():

                    with psycopg.connect(
                        test_dsn
                    ) as baglanti:

                        baglanti.execute("""
                            INSERT INTO test_ana
                            VALUES (2, 'ikinci', 40)
                        """)

                        baglanti.execute("""
                            INSERT INTO test_alt
                            VALUES (2, 999)
                        """)

                onceki = kayit_sayisi()

                hata = hata_bekle(
                    lambda: calistir(
                        rollback_islemi,
                        "rollback_testi"
                    ),
                    "23503",
                    1
                )

                assert con.execute("""
                    SELECT COUNT(*)
                    FROM test_ana
                    WHERE id = 2
                """).fetchone()[0] == 0

                assert hata.kaydedildi

                assert (
                    kayit_sayisi()
                    == onceki + 1
                )

                print(
                    "BASARILI: Hatali islem "
                    "butunuyle geri alindi"
                )

                print(
                    "BASARILI: Rollback sonrasi "
                    "hata kaydi korundu"
                )

                assert baglanti_hatasi_mi(
                    psycopg.OperationalError()
                )

                assert not baglanti_hatasi_mi(
                    errors.UniqueViolation()
                )

                assert hata_kodu_al(
                    errors.UniqueViolation()
                ) == "23505"

                print(
                    "BASARILI: Hata siniflandirma"
                )

                onceki = kayit_sayisi()

                assert hata_kaydet(
                    islem_adi="qdrant_testi",
                    hata_kodu="QDRANT_TIMEOUT",
                    mesaj="Baglanti zaman asimi.",
                    kaynak_veritabani="qdrant",
                    dsn=test_dsn
                )

                assert (
                    kayit_sayisi()
                    == onceki + 1
                )

                print(
                    "BASARILI: Ortak Qdrant "
                    "hata kaydi"
                )

                gecersiz_dsn = make_conninfo(
                    test_dsn,
                    dbname=(
                        "olmayan_"
                        + uuid.uuid4().hex[:8]
                    )
                )

                hata = hata_bekle(
                    lambda: guvenli_calistir(
                        kalici_baglanti_hatasi,
                        "kayit_baglanti_hatasi",
                        hata_dsn=gecersiz_dsn,
                        tekrar_guvenli=False
                    ),
                    "08000",
                    1
                )

                assert hata.kaydedildi is False

                print(
                    "BASARILI: Hata kaydi "
                    "baglanti sorunu asil hatayi gizlemedi"
                )

                onceki = kayit_sayisi()

                try:

                    calistir(
                        lambda: int("abc"),
                        "python_hatasi"
                    )

                except ValueError:

                    pass

                else:

                    raise AssertionError(
                        "Python hatasi bekleniyordu."
                    )

                assert kayit_sayisi() == onceki

                print(
                    "BASARILI: Python hatalari "
                    "veritabani hatasi sayilmadi"
                )

                assert con.execute("""
                    SELECT COUNT(*)
                    FROM test_ana
                """).fetchone()[0] == 1

                assert con.execute("""
                    SELECT COUNT(*)
                    FROM test_alt
                """).fetchone()[0] == 0

                print(
                    "BASARILI: Nihai veri "
                    "butunlugu kontrolu"
                )

                print(
                    f"Toplam hata kaydi: "
                    f"{kayit_sayisi()}"
                )

                print(
                    "\nTUM HATA YONETIMI "
                    "TESTLERI BASARILI"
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
