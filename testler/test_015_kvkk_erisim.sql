BEGIN;

SET LOCAL plpgsql.check_asserts = on;

INSERT INTO public.kullanici (
    kullanici_id,
    ad_soyad,
    eposta,
    sifre_ozeti,
    rol,
    aktif_mi,
    olusturma_zamani
)
VALUES
    (9501, 'Test Hekim', 'kvkk-hekim@test.local',
     'test', 'hekim', TRUE, NOW()),
    (9502, 'Test Hasta A', 'kvkk-hasta-a@test.local',
     'test', 'hasta', TRUE, NOW()),
    (9503, 'Test Hasta B', 'kvkk-hasta-b@test.local',
     'test', 'hasta', TRUE, NOW());

INSERT INTO public.sorgu (
    sorgu_id,
    sorgu_kaynagi,
    sonuc_sayisi,
    hekim_id
)
VALUES
    (9601, U&'y\00FCklenen', 10, 9501);

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'hekim';
SET LOCAL app.kullanici_id = '9501';

SELECT public.paylasim_olustur(
    9501, 9601,
    'kvkk-hasta-a@test.local',
    'Test A', 'Kontrol'
);

SELECT public.paylasim_olustur(
    9501, 9601,
    'kvkk-hasta-b@test.local',
    'Test B', 'Kontrol'
);

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 2
        FROM public.hekim_paylasimlari()
    );

    RAISE NOTICE 'TEST 01 BASARILI: Hekim paylasim olusturabiliyor';
END
$$;

RESET ROLE;

SELECT set_config(
    'test.paylasim_a',
    paylasim_id::TEXT,
    TRUE
)
FROM public.paylasim
WHERE hasta_id = 9502
  AND sorgu_id = 9601;

SELECT set_config(
    'test.paylasim_b',
    paylasim_id::TEXT,
    TRUE
)
FROM public.paylasim
WHERE hasta_id = 9503
  AND sorgu_id = 9601;

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'hasta';
SET LOCAL app.kullanici_id = '9502';

DO $$
BEGIN
    ASSERT public.kvkk_onay_durumu() = FALSE;

    RAISE NOTICE 'TEST 02 BASARILI: Hasta henuz onay vermemis';

    ASSERT (
        SELECT COUNT(*) = 0
        FROM public.hasta_paylasimlari()
    );

    RAISE NOTICE 'TEST 03 BASARILI: Onaysiz hasta paylasimlarini okuyamiyor';

    ASSERT NOT EXISTS (
        SELECT paylasim_id
        FROM public.paylasim
        WHERE hasta_id = 9502
    );

    RAISE NOTICE 'TEST 04 BASARILI: Dogrudan tablo erisimi engellendi';

    BEGIN
        PERFORM public.paylasim_goruntulendi(
            current_setting('test.paylasim_a')::BIGINT
        );

        RAISE EXCEPTION 'Onaysiz hasta goruntuleme kaydi olusturdu';

    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;

    RAISE NOTICE 'TEST 05 BASARILI: Onaysiz goruntuleme engellendi';

    ASSERT public.kvkk_onayla() = TRUE;
    ASSERT public.kvkk_onay_durumu() = TRUE;

    RAISE NOTICE 'TEST 06 BASARILI: KVKK onayi kaydedildi';

    ASSERT (
        SELECT COUNT(*) = 1
        FROM public.hasta_paylasimlari()
        WHERE hasta_id = 9502
    );

    RAISE NOTICE 'TEST 07 BASARILI: Onayli hasta kendi paylasimini okuyabiliyor';

    ASSERT NOT EXISTS (
        SELECT 1
        FROM public.hasta_paylasimlari()
        WHERE hasta_id = 9503
    );

    RAISE NOTICE 'TEST 08 BASARILI: Baska hastanin paylasimi gizli';

    ASSERT public.paylasim_goruntulendi(
        current_setting('test.paylasim_a')::BIGINT
    );

    RAISE NOTICE 'TEST 09 BASARILI: Onayli goruntuleme kaydedildi';

    ASSERT public.kvkk_onayla() = FALSE;

    RAISE NOTICE 'TEST 10 BASARILI: Tekrar KVKK onayi engellendi';
END
$$;

SET LOCAL app.kullanici_id = '9503';

DO $$
BEGIN
    ASSERT public.kvkk_onay_durumu() = FALSE;

    ASSERT (
        SELECT COUNT(*) = 0
        FROM public.hasta_paylasimlari()
    );

    RAISE NOTICE 'TEST 11 BASARILI: Onay hastalar arasinda aktarilmiyor';
END
$$;

SET LOCAL app.rol = 'hekim';
SET LOCAL app.kullanici_id = '9501';

DO $$
BEGIN
    ASSERT public.paylasim_geri_al(
        current_setting('test.paylasim_a')::BIGINT
    );

    RAISE NOTICE 'TEST 12 BASARILI: Hekim paylasimi geri alabiliyor';
END
$$;

SET LOCAL app.rol = 'hasta';
SET LOCAL app.kullanici_id = '9502';

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 0
        FROM public.hasta_paylasimlari()
    );

    RAISE NOTICE 'TEST 13 BASARILI: Geri alinan paylasim gizli';
END
$$;

RESET ROLE;

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 1
        FROM public.denetim_kaydi
        WHERE kullanici_id = 9502
          AND islem_turu = 'kvkk_onayi'
          AND yeni_deger = '{"onaylandi": true}'::JSONB
    );

    RAISE NOTICE 'TEST 14 BASARILI: KVKK denetim kaydi dogru';
END
$$;

SELECT 'TUM KVKK ERISIM TESTLERI BASARILI';

ROLLBACK;