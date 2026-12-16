import os
import psycopg

from pathlib import Path
from testler.sql_test_yardimci import sql_test_govdesi
from uuid import uuid4

from testler.kullanici_hesap_test import reddedilmeli


def main():

    klasor = Path("veritabani/pgvector")

    ek = uuid4().hex[:12]

    with psycopg.connect(os.environ["POSTGRES_DSN"]) as con:

        def deger(sorgu, parametreler=()):

            return con.execute(
                sorgu, parametreler
            ).fetchone()[0]

        def oturum(rol, kimlik):

            con.execute("RESET ROLE")
            con.execute("SET LOCAL ROLE uygulama")

            con.execute("""
                SELECT
                    set_config('app.rol', %s, true),
                    set_config(
                        'app.kullanici_id', %s, true
                    )
            """, (rol, str(kimlik)))

        try:

            con.execute("SET LOCAL lock_timeout = '5s'")

            for ad in (
                "015_kullanici_hesap_fonksiyonlari.sql",
                "016_sistem_ayarlari.sql"
            ):

                con.execute(
                    sql_test_govdesi(
                        (klasor / ad).read_text(
                            encoding="utf-8-sig"
                        )
                    )
                )

            hesaplar = {}

            for ad, rol, aktif in (
                ("hekim", "hekim", True),
                ("hasta", "hasta", True),
                ("yonetici", "yonetici", True),
                ("pasif", "yonetici", False)
            ):

                hesaplar[ad] = deger("""
                    INSERT INTO public.kullanici (
                        ad_soyad,
                        eposta,
                        rol,
                        aktif_mi,
                        olusturma_zamani
                    )
                    VALUES (%s, %s, %s, %s, NOW())
                    RETURNING kullanici_id
                """, (
                    ad,
                    f"ayar-{ad}-{ek}@test.invalid",
                    rol,
                    aktif
                ))

            assert deger("""
                SELECT COUNT(*)
                FROM public.sistem_ayari
            """) == 1

            assert deger("""
                SELECT vektor_veritabani
                FROM public.sistem_ayari
            """) == "pgvector"

            print("BASARILI: Tek satir ve varsayilan pgvector")

            reddedilmeli(
                con,
                """
                INSERT INTO public.sistem_ayari
                VALUES (2, 'qdrant')
                """,
                kod="23514"
            )

            reddedilmeli(
                con,
                """
                UPDATE public.sistem_ayari
                SET vektor_veritabani = 'gecersiz'
                """,
                kod="23514"
            )

            print("BASARILI: Tablo butunluk kisitlari")

            for rol in ("hekim", "hasta", "yonetici"):

                oturum(rol, hesaplar[rol])

                assert deger("""
                    SELECT public.vektor_veritabani_oku()
                """) == "pgvector"

                reddedilmeli(
                    con,
                    "SELECT * FROM public.sistem_ayari"
                )

                reddedilmeli(
                    con,
                    """
                    UPDATE public.sistem_ayari
                    SET vektor_veritabani = 'qdrant'
                    """
                )

                reddedilmeli(
                    con,
                    "DELETE FROM public.sistem_ayari"
                )

                if rol != "yonetici":

                    reddedilmeli(
                        con,
                        """
                        SELECT public.vektor_veritabani_degistir(
                            'qdrant'
                        )
                        """
                    )

                print("BASARILI: Ayar okuma ve yetkiler", rol)

            oturum("yonetici", hesaplar["yonetici"])

            assert deger("""
                SELECT public.vektor_veritabani_degistir(
                    'qdrant'
                )
            """) is True

            assert deger("""
                SELECT public.vektor_veritabani_oku()
            """) == "qdrant"

            print("BASARILI: Yonetici Qdrant secimi")

            for rol in ("hekim", "hasta"):

                oturum(rol, hesaplar[rol])

                assert deger("""
                    SELECT public.vektor_veritabani_oku()
                """) == "qdrant"

                print("BASARILI: Genel ayar degisikligi", rol)

            oturum("yonetici", hesaplar["yonetici"])

            assert deger("""
                SELECT public.vektor_veritabani_degistir(
                    'qdrant'
                )
            """) is False

            for gecersiz in ("gecersiz", "", None):

                reddedilmeli(
                    con,
                    """
                    SELECT public.vektor_veritabani_degistir(%s)
                    """,
                    (gecersiz,),
                    "22023"
                )

            print("BASARILI: Tekrar ve gecersiz secimler")

            assert deger("""
                SELECT public.vektor_veritabani_degistir(
                    'pgvector'
                )
            """) is True

            print("BASARILI: Pgvector secimine geri donus")

            for rol, kimlik in (
                ("yonetici", hesaplar["pasif"]),
                ("yonetici", hesaplar["hekim"]),
                ("", "")
            ):

                oturum(rol, kimlik)

                reddedilmeli(
                    con,
                    "SELECT public.vektor_veritabani_oku()"
                )

                reddedilmeli(
                    con,
                    """
                    SELECT public.vektor_veritabani_degistir(
                        'qdrant'
                    )
                    """
                )

            print("BASARILI: Pasif ve gecersiz oturumlar")

            con.execute("RESET ROLE")

            con.execute(
                "SET LOCAL ROLE uygulama_kimlik_giris"
            )

            reddedilmeli(
                con,
                "SELECT public.vektor_veritabani_oku()"
            )

            reddedilmeli(
                con,
                """
                SELECT public.vektor_veritabani_degistir(
                    'qdrant'
                )
                """
            )

            print("BASARILI: Kimlik giris rolu ayari degistiremiyor")

            con.execute("RESET ROLE")

            satirlar = con.execute("""
                SELECT
                    eski_deger,
                    yeni_deger,
                    kullanici_id
                FROM public.denetim_kaydi
                WHERE islem_turu =
                    'vektor_veritabani_degistirme'
                  AND kullanici_id = %s
                ORDER BY kayit_id
            """, (
                hesaplar["yonetici"],
            )).fetchall()

            assert satirlar == [
                (
                    {"vektor_veritabani": "pgvector"},
                    {"vektor_veritabani": "qdrant"},
                    hesaplar["yonetici"]
                ),
                (
                    {"vektor_veritabani": "qdrant"},
                    {"vektor_veritabani": "pgvector"},
                    hesaplar["yonetici"]
                )
            ]

            print("BASARILI: Iki dogru denetim kaydi")
            print("BASARILI: Basarisiz islemler kayit uretmedi")

            print("\nTUM SISTEM AYARI TESTLERI BASARILI")

        finally:

            con.rollback()

            print("ROLLBACK: Gecici degisiklikler geri alindi")


if __name__ == "__main__":
    main()
