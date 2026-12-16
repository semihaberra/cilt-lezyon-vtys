import os
import bcrypt
import psycopg

from pathlib import Path
from testler.sql_test_yardimci import sql_test_govdesi
from uuid import uuid4


def reddedilmeli(con, sorgu, parametreler=(), kod="42501"):

    try:

        with con.transaction():
            con.execute(sorgu, parametreler)

    except psycopg.Error as hata:

        assert hata.sqlstate == kod, hata.sqlstate

    else:

        raise AssertionError("Yetkisiz veya gecersiz islem kabul edildi.")


def main():

    betik = Path(
        "veritabani/pgvector/015_kullanici_hesap_fonksiyonlari.sql"
    ).read_text(encoding="utf-8-sig")
    betik = sql_test_govdesi(betik)

    ek = uuid4().hex[:12]

    eski_ozet = bcrypt.hashpw(
        b"TestEski123",
        bcrypt.gensalt(rounds=4)
    ).decode()

    yeni_ozet = bcrypt.hashpw(
        b"TestYeni456",
        bcrypt.gensalt(rounds=4)
    ).decode()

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
                    set_config('app.kullanici_id', %s, true)
            """, (rol, str(kimlik)))

        try:

            con.execute("SET LOCAL lock_timeout = '5s'")
            con.execute(betik)

            hesaplar = {}

            for ad, rol, aktif, ozet in (
                ("hekim", "hekim", True, eski_ozet),
                ("hasta", "hasta", True, eski_ozet),
                ("yonetici", "yonetici", True, eski_ozet),
                ("pasif", "hekim", False, eski_ozet),
                ("davetli", "hasta", True, None)
            ):

                eposta = f"{ad}-{ek}@test.invalid"

                kimlik = deger("""
                    INSERT INTO public.kullanici (
                        ad_soyad,
                        eposta,
                        rol,
                        aktif_mi,
                        sifre_ozeti,
                        olusturma_zamani
                    )
                    VALUES (%s, %s, %s, %s, %s, NOW())
                    RETURNING kullanici_id
                """, (ad, eposta, rol, aktif, ozet))

                hesaplar[ad] = (kimlik, eposta)

            hekim, hekim_eposta = hesaplar["hekim"]
            hasta, hasta_eposta = hesaplar["hasta"]
            yonetici, _ = hesaplar["yonetici"]
            pasif, pasif_eposta = hesaplar["pasif"]
            davetli, davetli_eposta = hesaplar["davetli"]

            con.execute("SET LOCAL ROLE uygulama_kimlik_giris")

            kayit = con.execute("""
                SELECT *
                FROM public.giris_bilgisi_oku(%s)
            """, (" " + hekim_eposta.upper() + " ",)).fetchone()

            assert kayit == (
                hekim, "hekim", "hekim", True, eski_ozet
            )

            assert bcrypt.checkpw(
                b"TestEski123",
                kayit[4].encode()
            )

            assert not bcrypt.checkpw(
                b"YanlisSifre",
                kayit[4].encode()
            )

            print("BASARILI: E-posta normalizasyonu ve bcrypt girisi")

            assert con.execute("""
                SELECT *
                FROM public.giris_bilgisi_oku(%s)
            """, (f"yok-{ek}@test.invalid",)).fetchone() is None

            print("BASARILI: Olmayan kullanici")

            kayit = con.execute("""
                SELECT *
                FROM public.giris_bilgisi_oku(%s)
            """, (pasif_eposta,)).fetchone()

            assert kayit[3] is False

            reddedilmeli(
                con,
                "SELECT public.giris_kaydi_olustur(%s, 'sifre')",
                (pasif,)
            )

            print("BASARILI: Pasif hesap")

            kayit = con.execute("""
                SELECT *
                FROM public.giris_bilgisi_oku(%s)
            """, (davetli_eposta,)).fetchone()

            assert kayit[4] is None

            reddedilmeli(
                con,
                "SELECT public.giris_kaydi_olustur(%s, 'sifre')",
                (davetli,)
            )

            print("BASARILI: Sifresi belirlenmemis hesap")

            for yontem in ("sifre", "google"):

                assert deger("""
                    SELECT public.giris_kaydi_olustur(%s, %s)
                """, (hekim, yontem)) is True

            print("BASARILI: Sifre ve Google giris denetimi")

            reddedilmeli(
                con,
                "SELECT public.giris_kaydi_olustur(%s, 'gecersiz')",
                (hekim,),
                "22023"
            )

            reddedilmeli(
                con,
                "SELECT * FROM public.kullanici"
            )

            reddedilmeli(
                con,
                "SELECT public.kendi_sifre_ozetini_oku()"
            )

            print("BASARILI: Giris rolu yetki sinirlari")

            oturum("hekim", hekim)

            assert deger("""
                SELECT public.kendi_sifre_ozetini_oku()
            """) == eski_ozet

            reddedilmeli(
                con,
                "SELECT * FROM public.giris_bilgisi_oku(%s)",
                (hasta_eposta,)
            )

            reddedilmeli(
                con,
                "SELECT public.giris_kaydi_olustur(%s, 'google')",
                (hekim,)
            )

            print("BASARILI: Uygulama rolunden genel giris erisimi yok")

            reddedilmeli(
                con,
                "SELECT public.sifre_degistir(%s, %s)",
                ("yanlis", yeni_ozet)
            )

            reddedilmeli(
                con,
                "SELECT public.sifre_degistir(%s, %s)",
                (eski_ozet, "gecersiz"),
                "22023"
            )

            assert deger("""
                SELECT public.sifre_degistir(%s, %s)
            """, (eski_ozet, yeni_ozet)) is True

            assert deger("""
                SELECT public.kendi_sifre_ozetini_oku()
            """) == yeni_ozet

            assert bcrypt.checkpw(
                b"TestYeni456",
                yeni_ozet.encode()
            )

            print("BASARILI: Sifre degistirme")

            reddedilmeli(
                con,
                "SELECT public.sifre_degistir(%s, %s)",
                (eski_ozet, yeni_ozet)
            )

            assert deger("""
                SELECT public.sifre_degistir(%s, %s)
            """, (yeni_ozet, yeni_ozet)) is False

            print("BASARILI: Eski ozet ve tekrar degistirme kontrolu")

            reddedilmeli(
                con,
                "SELECT public.kvkk_onayla()"
            )

            reddedilmeli(
                con,
                "SELECT public.hesap_silme_talebi_olustur()"
            )

            print("BASARILI: Hekim hasta islemlerini yapamiyor")

            oturum("hasta", hasta)

            assert deger("""
                SELECT public.kendi_sifre_ozetini_oku()
            """) == eski_ozet

            print("BASARILI: Sifre degisikligi diger hesabi etkilemedi")

            assert deger("""
                SELECT public.kvkk_onay_durumu()
            """) is False

            assert deger("""
                SELECT public.kvkk_onayla()
            """) is True

            assert deger("""
                SELECT public.kvkk_onay_durumu()
            """) is True

            assert deger("""
                SELECT public.kvkk_onayla()
            """) is False

            print("BASARILI: KVKK onayi ve tekrar kontrolu")

            assert deger("""
                SELECT public.hesap_silme_talebi_olustur()
            """) is True

            assert deger("""
                SELECT public.hesap_silme_talebi_olustur()
            """) is False

            print("BASARILI: Hesap silme talebi ve tekrar kontrolu")

            oturum("hasta", davetli)

            assert deger("""
                SELECT public.kvkk_onay_durumu()
            """) is False

            assert deger("""
                SELECT public.kendi_sifre_ozetini_oku()
            """) is None

            reddedilmeli(
                con,
                "SELECT public.sifre_degistir(NULL, %s)",
                (yeni_ozet,)
            )

            print("BASARILI: Diger hasta izolasyonu ve davetli hesap")

            oturum("yonetici", yonetici)

            reddedilmeli(
                con,
                "SELECT public.kvkk_onayla()"
            )

            reddedilmeli(
                con,
                "SELECT public.hesap_silme_talebi_olustur()"
            )

            print("BASARILI: Yonetici hasta islemlerini yapamiyor")

            for rol, kimlik in (
                ("hekim", pasif),
                ("hasta", hekim),
                ("hekim", -1),
                ("", "")
            ):

                oturum(rol, kimlik)

                reddedilmeli(
                    con,
                    "SELECT public.kendi_sifre_ozetini_oku()"
                )

            print("BASARILI: Pasif, uyumsuz ve gecersiz oturumlar")

            con.execute("RESET ROLE")

            assert deger("""
                SELECT aktif_mi
                FROM public.kullanici
                WHERE kullanici_id = %s
            """, (hasta,)) is True

            print("BASARILI: Silme talebi hesabi otomatik silmedi")

            satirlar = con.execute("""
                SELECT
                    islem_turu,
                    kullanici_id,
                    eski_deger,
                    yeni_deger
                FROM public.denetim_kaydi
                WHERE kullanici_id = ANY(%s)
                ORDER BY kayit_id
            """, ([x[0] for x in hesaplar.values()],)).fetchall()

            assert satirlar == [
                ("giris", hekim, None, {"yontem": "sifre"}),
                ("giris", hekim, None, {"yontem": "google"}),
                ("sifre_degistirme", hekim, None, {"degistirildi": True}),
                ("kvkk_onayi", hasta, None, {"onaylandi": True}),
                ("hesap_silme_talebi", hasta, None, {"durum": "bekliyor"})
            ]

            print("BASARILI: Bes dogru denetim kaydi")
            print("BASARILI: Denetim kayitlarinda sifre ozeti yok")
            print("BASARILI: Basarisiz ve tekrarlanan islemler kayit uretmedi")

            print("\nTUM KULLANICI HESAP TESTLERI BASARILI")

        finally:

            con.rollback()

            print("ROLLBACK: Gecici hesaplar ve SQL degisiklikleri geri alindi")

        assert deger("""
            SELECT COUNT(*)
            FROM public.kullanici
            WHERE eposta LIKE %s
        """, (f"%-{ek}@test.invalid",)) == 0

        print("BASARILI: Gecici kullanicilar kalici degil")


if __name__ == "__main__":
    main()
