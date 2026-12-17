BEGIN;

SET LOCAL plpgsql.check_asserts = on;

INSERT INTO public.kullanici (
    kullanici_id, ad_soyad, eposta,
    sifre_ozeti, rol, aktif_mi, olusturma_zamani
)
VALUES
    (9001, 'Hekim A', 'a@test.local',
     'test', 'hekim', TRUE, NOW()),
    (9002, 'Hekim B', 'b@test.local',
     'test', 'hekim', TRUE, NOW()),
    (9003, 'Hasta A', 'ha@test.local',
     'test', 'hasta', TRUE, NOW()),
    (9004, 'Hasta B', 'hb@test.local',
     'test', 'hasta', TRUE, NOW()),
    (9005, 'Pasif Hekim', 'ph@test.local',
     'test', 'hekim', FALSE, NOW()),
    (9006, 'Pasif Hasta', 'pa@test.local',
     'test', 'hasta', FALSE, NOW()),
    (9007, 'Paylasimsiz Hasta', 'hs@test.local',
     'test', 'hasta', TRUE, NOW());

INSERT INTO public.sorgu (
    sorgu_id, sorgu_kaynagi, sonuc_sayisi, hekim_id
)
VALUES
    (9101, U&'y\00FCklenen', 10, 9001),
    (9102, U&'y\00FCklenen', 10, 9001),
    (9103, U&'y\00FCklenen', 10, 9002);

UPDATE public.kullanici
SET kvkk_onay_zamani = NOW()
WHERE kullanici_id IN (9003, 9004, 9007)
  AND rol = 'hasta'
  AND aktif_mi = TRUE;

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'hekim';
SET LOCAL app.kullanici_id = '9001';

SELECT public.paylasim_olustur(
    9001, 9101, 'ha@test.local',
    'A notu', '1 ay sonra'
);

SELECT public.paylasim_olustur(
    9001, 9101, 'hb@test.local',
    'B notu', '3 ay sonra'
);

SELECT public.paylasim_olustur(
    9001, 9102, 'ha@test.local',
    'Geri alinacak not', '6 ay sonra'
);

SELECT public.paylasim_geri_al(paylasim_id)
FROM public.paylasim
WHERE sorgu_id = 9102;

SET LOCAL app.kullanici_id = '9002';

SELECT public.paylasim_olustur(
    9002, 9103, 'hb@test.local',
    'Diger hekim notu', '1 ay sonra'
);

SET LOCAL app.kullanici_id = '9001';

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 3
        FROM public.hekim_paylasimlari()
    ), 'Hekim A kayit sayisi hatali';
END
$$;

SELECT 'BASARILI 01: Hekim A kendi uc paylasimini goruyor';

DO $$
BEGIN
    ASSERT (
        SELECT BOOL_AND(hekim_id = 9001)
        FROM public.hekim_paylasimlari()
    ), 'Baska hekim kaydi goruldu';
END
$$;

SELECT 'BASARILI 02: Hekimler arasinda veri izolasyonu';

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 1
        FROM public.hekim_paylasimlari()
        WHERE aktif_mi = FALSE
    ), 'Geri alinan kayit eksik';
END
$$;

SELECT 'BASARILI 03: Hekim geri aldigi paylasimi gorebiliyor';

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 2
        FROM public.hekim_paylasimlari()
        WHERE hasta_eposta = 'ha@test.local'
    ), 'Hasta e-postasi hatali';
END
$$;

SELECT 'BASARILI 04: Hasta e-postalari dogru';

SET LOCAL app.kullanici_id = '9002';

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 1
        FROM public.hekim_paylasimlari()
        WHERE hekim_id = 9002
    ), 'Hekim B kayitlari hatali';
END
$$;

SELECT 'BASARILI 05: Hekim B kendi kaydini goruyor';

SET LOCAL app.rol = 'hasta';
SET LOCAL app.kullanici_id = '9003';

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 1
        FROM public.hasta_paylasimlari()
    ), 'Hasta A kayit sayisi hatali';

    ASSERT (
        SELECT COUNT(*) = 1
        FROM public.hasta_paylasimlari()
        WHERE hasta_id = 9003
          AND hekim_adi = 'Hekim A'
          AND hekim_notu = 'A notu'
          AND kontrol_onerisi = '1 ay sonra'
    ), 'Hasta ozeti hatali';
END
$$;

SELECT 'BASARILI 06: Hasta A ozeti dogru';

DO $$
BEGIN
    ASSERT NOT EXISTS (
        SELECT 1
        FROM public.hasta_paylasimlari()
        WHERE hekim_notu = 'Geri alinacak not'
    ), 'Geri alinan paylasim hastaya gorunuyor';
END
$$;

SELECT 'BASARILI 07: Geri alinan paylasim hastadan gizleniyor';

SET LOCAL app.kullanici_id = '9004';

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 2
        FROM public.hasta_paylasimlari()
    ), 'Hasta B kayit sayisi hatali';

    ASSERT (
        SELECT BOOL_AND(hasta_id = 9004)
        FROM public.hasta_paylasimlari()
    ), 'Baska hasta kaydi goruldu';
END
$$;

SELECT 'BASARILI 08: Hastalar arasinda veri izolasyonu';

SET LOCAL app.kullanici_id = '9007';

DO $$
BEGIN
    ASSERT NOT EXISTS (
        SELECT 1 FROM public.hasta_paylasimlari()
    ), 'Paylasimsiz hasta kayit goruyor';
END
$$;

SELECT 'BASARILI 09: Paylasimi olmayan hasta bos sonuc aliyor';

DO $$
BEGIN
    BEGIN
        PERFORM * FROM public.hekim_paylasimlari();
        RAISE EXCEPTION 'Hasta hekim fonksiyonuna eristi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 10: Hasta hekim fonksiyonuna erisemiyor';

SET LOCAL app.rol = 'hekim';
SET LOCAL app.kullanici_id = '9001';

DO $$
BEGIN
    BEGIN
        PERFORM * FROM public.hasta_paylasimlari();
        RAISE EXCEPTION 'Hekim hasta fonksiyonuna eristi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 11: Hekim hasta fonksiyonuna erisemiyor';

SET LOCAL app.kullanici_id = '9005';

DO $$
BEGIN
    BEGIN
        PERFORM * FROM public.hekim_paylasimlari();
        RAISE EXCEPTION 'Pasif hekim erisim sagladi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 12: Pasif hekim engellendi';

SET LOCAL app.rol = 'hasta';
SET LOCAL app.kullanici_id = '9006';

DO $$
BEGIN
    BEGIN
        PERFORM * FROM public.hasta_paylasimlari();
        RAISE EXCEPTION 'Pasif hasta erisim sagladi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 13: Pasif hasta engellendi';

SET LOCAL app.kullanici_id = '9001';

DO $$
BEGIN
    BEGIN
        PERFORM * FROM public.hasta_paylasimlari();
        RAISE EXCEPTION 'Sahte rol kabul edildi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 14: Kullanici rolu uyumsuzlugu engellendi';

SET LOCAL app.kullanici_id = '';

DO $$
BEGIN
    BEGIN
        PERFORM * FROM public.hasta_paylasimlari();
        RAISE EXCEPTION 'Kimliksiz erisim kabul edildi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 15: Kimliksiz erisim engellendi';

DO $$
BEGIN
    BEGIN
        PERFORM eposta FROM public.kullanici;
        RAISE EXCEPTION 'Kullanici tablosuna dogrudan erisildi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 16: Kullanici tablosuna dogrudan erisim engellendi';

RESET ROLE;

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 4
        FROM public.eposta_kuyrugu
    ), 'E-posta kuyrugu uyumsuz';

    ASSERT (
        SELECT COUNT(*) = 4
        FROM public.denetim_kaydi
        WHERE islem_turu = 'paylasim_olusturma'
    ), 'Denetim kaydi uyumsuz';
END
$$;

SELECT 'BASARILI 17: E-posta tetikleyicisi uyumlu';
SELECT 'BASARILI 18: Paylasim olusturma denetim kayitlari uyumlu';

ROLLBACK;
