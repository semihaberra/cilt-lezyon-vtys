BEGIN;

SET LOCAL plpgsql.check_asserts = on;

INSERT INTO public.kullanici (
    kullanici_id, ad_soyad, eposta,
    sifre_ozeti, rol, aktif_mi, olusturma_zamani
)
VALUES
    (9201, 'Yonetici', 'admin@test.local',
     'test', 'yonetici', TRUE, NOW()),
    (9202, 'Hekim', 'hekim@test.local',
     'test', 'hekim', TRUE, NOW()),
    (9203, 'Hasta', 'hasta@test.local',
     'test', 'hasta', TRUE, NOW()),
    (9204, 'Pasif Yonetici', 'pasif@test.local',
     'test', 'yonetici', FALSE, NOW());

UPDATE public.kullanici
SET davet_token_ozeti = 'gizli_test_token'
WHERE kullanici_id = 9203;

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'yonetici';
SET LOCAL app.kullanici_id = '9201';

DO $$
BEGIN
    ASSERT (public.kullanici_olustur(
        ' Yeni Hekim ',
        ' YENI@TEST.LOCAL ',
        '$2b$12$' || repeat('A', 53),
        'hekim'
    ) > 0), '01 Yeni hekim olusturuldu';
END
$$;

SELECT 'BASARILI: 01 Yeni hekim olusturuldu';

DO $$
BEGIN
    ASSERT (public.kullanici_olustur(
        'Yeni Yonetici',
        'admin2@test.local',
        '$2b$12$' || repeat('A', 53),
        'yonetici'
    ) > 0), '02 Yeni yonetici olusturuldu';
END
$$;

SELECT 'BASARILI: 02 Yeni yonetici olusturuldu';

DO $$
BEGIN
    ASSERT (EXISTS (
        SELECT 1
        FROM public.kullanicilari_listele()
        WHERE ad_soyad = 'Yeni Hekim'
          AND eposta = 'yeni@test.local'
          AND rol = 'hekim'
          AND aktif_mi
    )), '03 Ad ve e-posta normalizasyonu dogru';
END
$$;

SELECT 'BASARILI: 03 Ad ve e-posta normalizasyonu dogru';

DO $$
BEGIN
    ASSERT ((
        SELECT COUNT(*) = 6
        FROM public.kullanicilari_listele()
    )), '04 Yonetici tum kullanicilari listeleyebiliyor';
END
$$;

SELECT 'BASARILI: 04 Yonetici tum kullanicilari listeleyebiliyor';

DO $$
BEGIN
    ASSERT ((
        SELECT COUNT(*) = 6
        FROM jsonb_object_keys(
            (
                SELECT to_jsonb(k)
                FROM public.kullanicilari_listele() k
                LIMIT 1
            )
        )
    )
    AND NOT EXISTS (
        SELECT 1
        FROM public.kullanicilari_listele() k
        WHERE to_jsonb(k) ? 'sifre_ozeti'
           OR to_jsonb(k) ? 'davet_token_ozeti'
    )), '05 Listeleme hassas alanlari icermiyor';
END
$$;

SELECT 'BASARILI: 05 Listeleme hassas alanlari icermiyor';

DO $$
BEGIN
    BEGIN
        PERFORM public.kullanici_olustur(
        'Tekrar', 'YENI@test.local', '$2b$12$' || repeat('A', 53), 'hekim'
    );
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '23505' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 06 Tekrarlanan e-posta engellendi';

DO $$
BEGIN
    BEGIN
        PERFORM public.kullanici_olustur(
        'Hasta', 'hasta2@test.local', '$2b$12$' || repeat('A', 53), 'hasta'
    );
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '22023' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 07 Hasta olusturma engellendi';

DO $$
BEGIN
    BEGIN
        PERFORM public.kullanici_olustur(
        'Hekim', 'duz@test.local', 'duz-sifre', 'hekim'
    );
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '22023' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 08 Acik sifre bicimi reddedildi';

DO $$
BEGIN
    BEGIN
        PERFORM public.kullanici_olustur(
        'Hekim', 'gecersiz-adres', '$2b$12$' || repeat('A', 53), 'hekim'
    );
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '22023' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 09 Gecersiz e-posta engellendi';

DO $$
BEGIN
    BEGIN
        PERFORM public.kullanici_olustur(
        '   ', 'bos@test.local', '$2b$12$' || repeat('A', 53), 'hekim'
    );
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '22023' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 10 Bos ad soyad engellendi';

DO $$
BEGIN
    ASSERT (public.kullanici_durum_degistir(9202, FALSE)), '11 Hekim pasiflestirildi';
END
$$;

SELECT 'BASARILI: 11 Hekim pasiflestirildi';

DO $$
BEGIN
    ASSERT (EXISTS (
        SELECT 1
        FROM public.kullanicilari_listele()
        WHERE kullanici_id = 9202
          AND aktif_mi = FALSE
    )), '12 Pasif durum dogrulandi';
END
$$;

SELECT 'BASARILI: 12 Pasif durum dogrulandi';

DO $$
BEGIN
    ASSERT (public.kullanici_durum_degistir(9202, FALSE) = FALSE), '13 Ayni durum tekrar kaydedilmiyor';
END
$$;

SELECT 'BASARILI: 13 Ayni durum tekrar kaydedilmiyor';

DO $$
BEGIN
    ASSERT (public.kullanici_durum_degistir(9202, TRUE)), '14 Hekim yeniden aktiflestirildi';
END
$$;

SELECT 'BASARILI: 14 Hekim yeniden aktiflestirildi';

DO $$
BEGIN
    BEGIN
        PERFORM public.kullanici_durum_degistir(9201, FALSE);
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '42501' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 15 Yonetici hesabi pasiflestirilemiyor';

DO $$
BEGIN
    BEGIN
        PERFORM public.kullanici_durum_degistir(9203, FALSE);
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '42501' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 16 Hasta hesabi pasiflestirilemiyor';

DO $$
BEGIN
    BEGIN
        PERFORM public.kullanici_durum_degistir(999999, FALSE);
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '42501' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 17 Olmayan kullanici reddedildi';

DO $$
BEGIN
    BEGIN
        PERFORM public.kullanici_durum_degistir(9202, NULL);
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '22023' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 18 Bos hesap durumu reddedildi';

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'hekim';
SET LOCAL app.kullanici_id = '9202';

DO $$
BEGIN
    BEGIN
        PERFORM public.kullanici_olustur(
        'Yetkisiz', 'yetkisiz@test.local', '$2b$12$' || repeat('A', 53), 'hekim'
    );
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '42501' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 19 Hekim hesap olusturamiyor';

DO $$
BEGIN
    BEGIN
        PERFORM public.kullanici_durum_degistir(9202, FALSE);
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '42501' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 20 Hekim hesap durumu degistiremiyor';

DO $$
BEGIN
    BEGIN
        PERFORM * FROM public.kullanicilari_listele();
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '42501' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 21 Hekim kullanicilari listeleyemiyor';

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'hasta';
SET LOCAL app.kullanici_id = '9203';

DO $$
BEGIN
    BEGIN
        PERFORM * FROM public.kullanicilari_listele();
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '42501' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 22 Hasta kullanicilari listeleyemiyor';

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'yonetici';
SET LOCAL app.kullanici_id = '9204';

DO $$
BEGIN
    BEGIN
        PERFORM * FROM public.kullanicilari_listele();
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '42501' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 23 Pasif yonetici engellendi';

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'yonetici';
SET LOCAL app.kullanici_id = '9202';

DO $$
BEGIN
    BEGIN
        PERFORM * FROM public.kullanicilari_listele();
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '42501' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 24 Gercek rol uyumsuzlugu engellendi';

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'yonetici';
SET LOCAL app.kullanici_id = '';

DO $$
BEGIN
    BEGIN
        PERFORM * FROM public.kullanicilari_listele();
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '42501' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 25 Kimliksiz oturum engellendi';

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'yonetici';
SET LOCAL app.kullanici_id = '9201';

DO $$
BEGIN
    BEGIN
        PERFORM sifre_ozeti FROM public.kullanici;
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '42501' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 26 Sifre ozetine dogrudan erisim engellendi';

DO $$
BEGIN
    BEGIN
        UPDATE public.kullanici
       SET aktif_mi = FALSE
       WHERE kullanici_id = 9202;
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '42501' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 27 Denetimsiz hesap guncelleme engellendi';

RESET ROLE;

DO $$
BEGIN
    ASSERT (EXISTS (
        SELECT 1
        FROM public.kullanici
        WHERE eposta = 'yeni@test.local'
          AND sifre_ozeti = ('$2b$12$' || repeat('A', 53))
    )), '28 Gonderilen ozet dogru saklandi';
END
$$;

SELECT 'BASARILI: 28 Gonderilen ozet dogru saklandi';

DO $$
BEGIN
    ASSERT ((
        SELECT COUNT(*) = 2
        FROM public.denetim_kaydi
        WHERE islem_turu = 'kullanici_olusturma'
          AND kullanici_id = 9201
          AND tablo_adi = 'kullanici'
    )), '29 Hesap olusturma denetimleri dogru';
END
$$;

SELECT 'BASARILI: 29 Hesap olusturma denetimleri dogru';

DO $$
BEGIN
    ASSERT ((
        SELECT COUNT(*) = 2
        FROM public.denetim_kaydi
        WHERE islem_turu = 'kullanici_durum_degistirme'
          AND ilgili_kayit_id = '9202'
          AND kullanici_id = 9201
          AND eski_deger->>'aktif_mi'
              <> yeni_deger->>'aktif_mi'
    )), '30 Durum degisikligi denetimleri dogru';
END
$$;

SELECT 'BASARILI: 30 Durum degisikligi denetimleri dogru';

DO $$
BEGIN
    ASSERT ((
        SELECT COUNT(*) = 4
        FROM public.denetim_kaydi
    )
    AND NOT EXISTS (
        SELECT 1
        FROM public.denetim_kaydi
        WHERE eski_deger::TEXT LIKE '%sifre%'
           OR yeni_deger::TEXT LIKE '%sifre%'
           OR eski_deger::TEXT LIKE '%token%'
           OR yeni_deger::TEXT LIKE '%token%'
    )), '31 Denetim kayitlari hassas bilgi icermiyor';
END
$$;

SELECT 'BASARILI: 31 Denetim kayitlari hassas bilgi icermiyor';

ALTER TABLE public.denetim_kaydi
ADD CONSTRAINT test_kullanici_denetim_hatasi
CHECK (
    islem_turu NOT IN (
        'kullanici_olusturma',
        'kullanici_durum_degistirme'
    )
)
NOT VALID;

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'yonetici';
SET LOCAL app.kullanici_id = '9201';

DO $$
BEGIN
    BEGIN
        PERFORM public.kullanici_olustur(
        'Rollback', 'rollback@test.local', '$2b$12$' || repeat('A', 53), 'hekim'
    );
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '23514' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 32 Hesap olusturmada denetim hatasi yakalandi';

DO $$
BEGIN
    ASSERT (NOT EXISTS (
        SELECT 1
        FROM public.kullanicilari_listele()
        WHERE eposta = 'rollback@test.local'
    )), '33 Denetim hatasinda hesap olusturulmadi';
END
$$;

SELECT 'BASARILI: 33 Denetim hatasinda hesap olusturulmadi';

DO $$
BEGIN
    BEGIN
        PERFORM public.kullanici_durum_degistir(9202, FALSE);
        RAISE EXCEPTION 'Beklenen hata olusmadi';
    EXCEPTION WHEN SQLSTATE '23514' THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI: 34 Durum degisikliginde denetim hatasi yakalandi';

DO $$
BEGIN
    ASSERT (EXISTS (
        SELECT 1
        FROM public.kullanicilari_listele()
        WHERE kullanici_id = 9202
          AND aktif_mi = TRUE
    )), '35 Denetim hatasinda hesap durumu korunuyor';
END
$$;

SELECT 'BASARILI: 35 Denetim hatasinda hesap durumu korunuyor';

RESET ROLE;

DO $$
BEGIN
    ASSERT (NOT has_column_privilege(
        'kullanici_yonetim_sahibi',
        'public.kullanici',
        'sifre_ozeti',
        'SELECT'
    )
    AND NOT has_column_privilege(
        'kullanici_yonetim_sahibi',
        'public.kullanici',
        'davet_token_ozeti',
        'SELECT'
    )
    AND NOT has_function_privilege(
        'uygulama',
        'public.yonetici_oturum_id()',
        'EXECUTE'
    )), '36 En az yetki ilkesi korunuyor';
END
$$;

SELECT 'BASARILI: 36 En az yetki ilkesi korunuyor';

ROLLBACK;
