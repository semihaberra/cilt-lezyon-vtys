import os
from uuid import uuid4
from decimal import Decimal

import psycopg


def main():
    taban = 1000000000 + uuid4().int % 500000000

    hekim_a = taban
    hekim_b = taban + 1
    hasta = taban + 2
    yonetici = taban + 3

    q1 = taban + 10
    q2 = taban + 11
    q3 = taban + 12

    gun = "2000-01-01"

    basarili = 0

    def kontrol(kosul, ad):
        nonlocal basarili
        assert kosul, ad
        basarili += 1
        print("BASARILI:", ad)

    with psycopg.connect(os.environ["POSTGRES_DSN"]) as con:

        assert con.info.dbname == "vtys"

        def sorgu(sql, parametreler=()):
            return con.execute(sql, parametreler).fetchall()

        def tek(sql, parametreler=()):
            return con.execute(sql, parametreler).fetchone()[0]

        def oturum(rol, kimlik):
            con.execute("""
                SELECT set_config('app.rol', %s, true),
                       set_config('app.kullanici_id', %s, true)
            """, (rol, str(kimlik)))

        try:
            con.execute("SET LOCAL TIME ZONE 'UTC'")

            assert tek("""
                SELECT COUNT(*) FROM sorgu
                WHERE zaman::date = %s::date
            """, (gun,)) == 0

            bilinen = sorgu("""
                SELECT
                    t.ad,
                    array_agg(g.goruntu_id ORDER BY g.goruntu_id)
                FROM goruntu g
                JOIN lezyon l USING (lezyon_id)
                JOIN teshis t USING (teshis_id)
                WHERE NOT g.kopya_mi
                  AND t.ad <> 'bilinmiyor'
                GROUP BY t.ad
                HAVING COUNT(*) >= 2
                ORDER BY t.ad
                LIMIT 1
            """)

            assert bilinen

            teshis_adi, goruntuler = bilinen[0]
            g1, g2 = goruntuler[:2]

            g3 = tek("""
                SELECT g.goruntu_id
                FROM goruntu g
                JOIN lezyon l USING (lezyon_id)
                JOIN teshis t USING (teshis_id)
                WHERE NOT g.kopya_mi
                  AND t.ad = 'bilinmiyor'
                ORDER BY g.goruntu_id
                LIMIT 1
            """)

            for kimlik, rol in [
                (hekim_a, "hekim"),
                (hekim_b, "hekim"),
                (hasta, "hasta"),
                (yonetici, "yonetici")
            ]:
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
                    VALUES (%s, %s, %s, %s, %s, TRUE, NOW())
                """, (
                    kimlik,
                    "Rapor Testi",
                    f"rapor-{kimlik}@test.invalid",
                    uuid4().hex,
                    rol
                ))

            for kimlik, hekim, adet, sure in [
                (q1, hekim_a, 3, 100),
                (q2, hekim_a, 1, 200),
                (q3, hekim_b, 1, 300)
            ]:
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
                        %s, %s, %s::timestamptz,
                        %s, '{}'::jsonb, %s, %s
                    )
                """, (
                    kimlik, hekim, gun,
                    "y\u00fcklenen", adet, sure
                ))

            for kimlik, gid, sira, skor in [
                (q1, g1, 1, 0.95),
                (q1, g2, 2, 0.85),
                (q1, g3, 3, 0.75),
                (q2, g1, 1, 0.90),
                (q3, g3, 1, 0.80)
            ]:
                con.execute("""
                    INSERT INTO sorgu_sonucu (
                        sorgu_id,
                        goruntu_id,
                        sira,
                        benzerlik_skoru
                    )
                    VALUES (%s, %s, %s, %s)
                """, (kimlik, gid, sira, skor))

            for i, (kimlik, hekim, faydali) in enumerate([
                (q1, hekim_a, True),
                (q2, hekim_a, False),
                (q3, hekim_b, True)
            ]):
                con.execute("""
                    INSERT INTO geri_bildirim (
                        geribildirim_id,
                        sorgu_id,
                        hekim_id,
                        faydali_mi,
                        yorum,
                        zaman
                    )
                    VALUES (%s, %s, %s, %s, %s, NOW())
                """, (
                    taban + 20 + i,
                    kimlik,
                    hekim,
                    faydali,
                    "Rapor testi"
                ))

            for i, hekim in enumerate([
                hekim_a, hekim_a, hekim_b
            ]):
                con.execute("""
                    INSERT INTO denetim_kaydi (
                        kayit_id,
                        kullanici_id,
                        islem_turu,
                        tablo_adi,
                        ilgili_kayit_id,
                        zaman
                    )
                    VALUES (%s, %s, %s, %s, %s, NOW())
                """, (
                    taban + 30 + i,
                    hekim,
                    "rapor_testi",
                    "sorgu",
                    str(q1)
                ))

            print("Gecici test kayitlari hazirlandi.")

            con.execute("SET LOCAL ROLE uygulama")

            oturum("hekim", hekim_a)

            dagilim = {
                t: (s, y)
                for t, s, y in sorgu("""
                    SELECT teshis, sonuc_sayisi, yuzde
                    FROM v_sorgu_teshis_dagilimi
                    WHERE sorgu_id = %s
                """, (q1,))
            }

            kontrol(
                dagilim[teshis_adi] == (
                    2, Decimal("66.67")
                ),
                "Bilinen teshis yuzdesi"
            )

            kontrol(
                dagilim["bilinmiyor"] == (
                    1, Decimal("33.33")
                ),
                "Bilinmeyen teshis ayri grup"
            )

            kontrol(
                tek("""
                    SELECT COUNT(*)
                    FROM v_sorgu_teshis_dagilimi
                    WHERE sorgu_id = %s
                """, (q3,)) == 0,
                "Baska hekimin dagilimi gizli"
            )

            sonuc = tek("""
                SELECT sorgu_sonuclari_json(%s)
            """, (q1,))

            kontrol(
                len(sonuc) == 3,
                "JSON sonuc sayisi"
            )

            kontrol(
                [x["sira"] for x in sonuc] == [1, 2, 3],
                "JSON sonuc siralamasi"
            )

            kontrol(
                sonuc[2]["teshis"] == "bilinmiyor",
                "JSON bilinmeyen teshis"
            )

            kontrol(
                tek("""
                    SELECT sorgu_sonuclari_json(%s)
                """, (q3,)) == [],
                "Baska hekimin JSON sonuclari gizli"
            )

            kontrol(
                sorgu("""
                    SELECT hekim_id,
                           toplam_geri_bildirim,
                           faydali_sayisi,
                           faydalilik_yuzdesi
                    FROM v_geri_bildirim_istatistikleri
                """) == [
                    (hekim_a, 2, 1, Decimal("50.00"))
                ],
                "Hekim kendi faydalilik istatistigi"
            )

            kontrol(
                tek("""
                    SELECT COUNT(*)
                    FROM v_denetim_raporu
                """) == 0,
                "Hekim denetim kayitlarini goremez"
            )

            kontrol(
                tek("""
                    SELECT COUNT(*)
                    FROM v_gunluk_sorgu_istatistikleri
                """) == 0,
                "Hekim genel kullanim raporunu goremez"
            )

            oturum("hekim", hekim_b)

            kontrol(
                tek("""
                    SELECT sorgu_sonuclari_json(%s)
                """, (q1,)) == [],
                "Ikinci hekim ilk hekimin sorgusunu goremez"
            )

            kontrol(
                len(tek("""
                    SELECT sorgu_sonuclari_json(%s)
                """, (q3,))) == 1,
                "Ikinci hekim kendi sorgusunu gorur"
            )

            kontrol(
                tek("""
                    SELECT faydalilik_yuzdesi
                    FROM v_geri_bildirim_istatistikleri
                    WHERE hekim_id = %s
                """, (hekim_b,)) == Decimal("100.00"),
                "Ikinci hekimin faydalilik yuzdesi"
            )

            oturum("hasta", hasta)

            for ad in [
                "v_sorgu_teshis_dagilimi",
                "v_geri_bildirim_istatistikleri",
                "v_gunluk_sorgu_istatistikleri",
                "v_denetim_raporu"
            ]:
                kontrol(
                    tek(f"SELECT COUNT(*) FROM {ad}") == 0,
                    "Hasta erisimi kapali: " + ad
                )

            kontrol(
                tek("""
                    SELECT sorgu_sonuclari_json(%s)
                """, (q1,)) == [],
                "Hasta JSON sonuclarini goremez"
            )

            oturum("yonetici", yonetici)

            kontrol(
                tek("""
                    SELECT COUNT(DISTINCT sorgu_id)
                    FROM v_sorgu_teshis_dagilimi
                    WHERE sorgu_id IN (%s, %s, %s)
                """, (q1, q2, q3)) == 3,
                "Yonetici uc sorguyu da gorur"
            )

            kullanim = sorgu("""
                SELECT sorgu_sayisi, ortalama_ms, p95_ms
                FROM v_gunluk_sorgu_istatistikleri
                WHERE gun = %s::date
            """, (gun,))

            kontrol(
                kullanim == [
                    (3, Decimal("200.00"), Decimal("290.00"))
                ],
                "Gunluk sorgu sayisi ortalama ve p95"
            )

            kontrol(
                tek("""
                    SELECT COUNT(*)
                    FROM v_geri_bildirim_istatistikleri
                    WHERE hekim_id IN (%s, %s)
                """, (hekim_a, hekim_b)) == 2,
                "Yonetici iki hekimin geri bildirimini gorur"
            )

            denetim = sorgu("""
                SELECT kayit_id, sira
                FROM v_denetim_raporu
                WHERE kullanici_id = %s
                  AND islem_turu = 'rapor_testi'
                ORDER BY sira
            """, (hekim_a,))

            kontrol(
                denetim == [
                    (taban + 31, 1),
                    (taban + 30, 2)
                ],
                "Denetim kayitlarinin siralamasi"
            )

            kontrol(
                tek("""
                    SELECT COUNT(*)
                    FROM v_denetim_raporu
                    WHERE kullanici_id IN (%s, %s)
                      AND islem_turu = 'rapor_testi'
                """, (hekim_a, hekim_b)) == 3,
                "Yonetici tum test denetimlerini gorur"
            )

            oturum("", 0)

            kontrol(
                tek("""
                    SELECT sorgu_sonuclari_json(%s)
                """, (q1,)) == [],
                "Oturumsuz JSON erisimi kapali"
            )

        finally:
            con.rollback()
            print("Gecici kayitlar geri alindi.")

    with psycopg.connect(os.environ["POSTGRES_DSN"]) as con:
        kontrol(
            con.execute("""
                SELECT COUNT(*)
                FROM kullanici
                WHERE kullanici_id BETWEEN %s AND %s
            """, (taban, taban + 3)).fetchone()[0] == 0,
            "Test kullanicilari kalici degil"
        )

    print("\nToplam basarili kontrol:", basarili)
    print("TUM RAPOR TESTLERI BASARILI")


if __name__ == "__main__":
    main()
