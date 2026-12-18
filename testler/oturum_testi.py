import os

import numpy as np

from veritabani.depo import Filtre

from veritabani.oturum import (
    uygulama_baglantisi
)

from veritabani.oturumlu_pgvector_depo import (
    OturumluPgvectorDeposu
)


def oturum_kontrolu():

    for rol in ("hekim", "hasta", "yonetici"):

        with uygulama_baglantisi(
            1, rol, vektor=True
        ) as con:

            sonuc = con.execute("""
                SELECT
                    session_user,
                    current_user,
                    current_setting('app.rol', true),
                    current_setting('app.kullanici_id', true)
            """).fetchone()

            assert sonuc == (
                "uygulama_giris",
                "uygulama",
                rol,
                "1"
            )

            print("BASARILI: Oturum", rol)

            con.commit()

            temiz = con.execute("""
                SELECT
                    current_user,
                    NULLIF(current_setting('app.rol', true), ''),
                    NULLIF(
                        current_setting('app.kullanici_id', true),
                        ''
                    )
            """).fetchone()

            assert temiz == (
                "uygulama_giris",
                None,
                None
            )

            print("BASARILI: Commit izolasyonu", rol)


def arama_kontrolu():

    hekim = OturumluPgvectorDeposu(1, "hekim")
    hasta = OturumluPgvectorDeposu(1, "hasta")
    yonetici = OturumluPgvectorDeposu(1, "yonetici")

    hekim_sayi = hekim.say()
    hasta_sayi = hasta.say()
    yonetici_sayi = yonetici.say()

    assert hekim_sayi > 0
    assert hasta_sayi == 0
    assert yonetici_sayi == hekim_sayi

    print("BASARILI: Hekim goruntu sayisi", hekim_sayi)
    print("BASARILI: Hasta goruntu sayisi", hasta_sayi)
    print("BASARILI: Yonetici goruntu sayisi", yonetici_sayi)

    for model in ("clip", "biomedclip"):

        with hekim._baglan() as con:

            kayit = con.execute("""
                SELECT v.goruntu_id
                FROM public.goruntu_vektoru v
                JOIN public.model m
                    ON m.model_id = v.model_id
                JOIN public.goruntu g
                    ON g.goruntu_id = v.goruntu_id
                WHERE NOT g.kopya_mi
                  AND LOWER(m.ad) = LOWER(%s)
                ORDER BY v.goruntu_id
                LIMIT 1
            """, (model,)).fetchone()

            assert kayit is not None

        vektor = hekim.vektor_oku(
            kayit["goruntu_id"],
            model
        )

        assert isinstance(vektor, np.ndarray)
        assert vektor.shape == (512,)
        assert np.all(np.isfinite(vektor))

        print("BASARILI: Vektor okuma", model)

        sonuclar = hekim.ara(
            vektor, model, 5, Filtre()
        )

        assert len(sonuclar) == 5

        print("BASARILI: Hekim aramasi", model)

        gruplu = hekim.gruplu_ara(
            vektor, model, 5, Filtre()
        )

        assert len(gruplu) == 5
        assert len({s.lezyon_id for s in gruplu}) == 5

        print("BASARILI: Gruplu arama", model)

        sonuclar = yonetici.ara(
            vektor, model, 5, Filtre()
        )

        assert len(sonuclar) == 5

        print("BASARILI: Yonetici aramasi", model)


def yetki_kontrolu():

    with uygulama_baglantisi(1, "hekim") as con:

        kontroller = [
            ("paylasim", "INSERT"),
            ("eposta_kuyrugu", "INSERT"),
            ("denetim_kaydi", "SELECT"),
            ("mv_teshis_ozeti", "SELECT")
        ]

        for tablo, yetki in kontroller:

            izin = con.execute("""
                SELECT has_table_privilege(
                    current_user, %s, %s
                )
            """, (
                "public." + tablo,
                yetki
            )).fetchone()[0]

            assert not izin

            print(
                "BASARILI: Yetkisiz erisim engelli",
                tablo,
                yetki
            )

        con.rollback()

        temiz = con.execute("""
            SELECT
                current_user,
                NULLIF(current_setting('app.rol', true), ''),
                NULLIF(
                    current_setting('app.kullanici_id', true),
                    ''
                )
        """).fetchone()

        assert temiz == (
            "uygulama_giris",
            None,
            None
        )

        print("BASARILI: Rollback izolasyonu")

    for kimlik, rol in [
        (0, "hekim"),
        (-1, "hasta"),
        (True, "hekim"),
        (1, "gecersiz")
    ]:

        try:

            con = uygulama_baglantisi(kimlik, rol)

        except ValueError:

            print("BASARILI: Gecersiz oturum reddedildi")

        else:

            con.close()

            raise AssertionError(
                "Gecersiz oturum kabul edildi."
            )

    dsn = os.getenv("POSTGRES_DSN")

    if not dsn:

        raise RuntimeError(
            "Yonetici baglantisi testi icin POSTGRES_DSN gerekli."
        )

    try:

        con = uygulama_baglantisi(
            1, "hekim", dsn=dsn
        )

    except PermissionError:

        print("BASARILI: Yonetici baglantisi reddedildi")

    else:

        con.close()

        raise AssertionError(
            "Yonetici baglantisi kabul edildi."
        )


def main():

    oturum_kontrolu()
    arama_kontrolu()
    yetki_kontrolu()

    print("\nTUM OTURUM VE GUVENLIK TESTLERI BASARILI")


if __name__ == "__main__":

    main()
