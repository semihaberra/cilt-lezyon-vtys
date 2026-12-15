import os
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb


def main():

    taban = 1000000000 + uuid4().int % 500000000

    filtreler = [
        {
            "yas_min": 20,
            "yas_max": 60,
            "cinsiyet": "female",
            "bolge": "torso",
            "teshisler": ["melanoma"],
            "min_benzerlik": 0.5,
            "yalniz_bilinen": True
        },
        {
            "yas_min": 0,
            "yas_max": None,
            "cinsiyet": None,
            "bolge": "torso",
            "teshisler": [],
            "min_benzerlik": 0,
            "yalniz_bilinen": False
        },
        {
            "yas_min": None,
            "yas_max": None,
            "cinsiyet": None,
            "bolge": None,
            "teshisler": [],
            "min_benzerlik": None,
            "yalniz_bilinen": False,
            "haric_lezyon": "test_lezyon",
            "haric_hasta": "test_hasta"
        }
    ]

    beklenen = {
        "yas": 2,
        "cinsiyet": 1,
        "bolge": 2,
        "teshis": 1,
        "min_benzerlik": 2,
        "yalniz_bilinen": 1
    }

    with psycopg.connect(os.environ["POSTGRES_DSN"]) as con:

        assert con.info.dbname == "vtys"

        def oturum(rol):
            con.execute("""
                SELECT set_config('app.rol', %s, true),
                       set_config('app.kullanici_id', %s, true)
            """, (rol, str(taban)))

        def rapor():
            return dict(con.execute("""
                SELECT filtre, kullanim_sayisi
                FROM public.v_filtre_kullanim_istatistikleri
            """).fetchall())

        try:

            con.execute("SET LOCAL ROLE uygulama")
            oturum("yonetici")

            onceki = rapor()

            con.execute("RESET ROLE")

            con.execute("""
                INSERT INTO kullanici (
                    kullanici_id,
                    ad_soyad,
                    eposta,
                    sifre_ozeti,
                    rol,
                    aktif_mi,
                    olusturma_zamani
                )
                VALUES (
                    %s, %s, %s, %s,
                    'hekim', TRUE, NOW()
                )
            """, (
                taban,
                "Filtre Testi",
                f"filtre-{taban}@test.invalid",
                uuid4().hex
            ))

            for i, filtre in enumerate(filtreler):

                con.execute("""
                    INSERT INTO sorgu (
                        sorgu_id,
                        hekim_id,
                        zaman,
                        sorgu_kaynagi,
                        filtreler,
                        sonuc_sayisi,
                        yanit_suresi_ms
                    )
                    VALUES (
                        %s, %s, NOW(), %s,
                        %s, 0, 100
                    )
                """, (
                    taban + 10 + i,
                    taban,
                    "y\u00fcklenen",
                    Jsonb(filtre)
                ))

            con.execute("SET LOCAL ROLE uygulama")
            oturum("yonetici")

            sonraki = rapor()

            fark = {
                ad: sonraki.get(ad, 0) - onceki.get(ad, 0)
                for ad in set(onceki) | set(sonraki)
            }

            fark = {
                ad: sayi
                for ad, sayi in fark.items()
                if sayi != 0
            }

            assert fark == beklenen, fark

            for ad, sayi in sorted(fark.items()):
                print("BASARILI:", ad, sayi)

            for rol in ["hekim", "hasta", ""]:

                oturum(rol)

                assert rapor() == {}

                print(
                    "BASARILI: Erisim kapali:",
                    rol or "oturumsuz"
                )

        finally:
            con.rollback()
            print("Gecici kayitlar geri alindi.")

    print("TUM FILTRE RAPORU TESTLERI BASARILI")


if __name__ == "__main__":
    main()
