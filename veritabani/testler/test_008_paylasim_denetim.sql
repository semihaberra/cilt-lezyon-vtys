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
     'test', 'hasta', FALSE, NOW());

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

DO $$
BEGIN
    ASSERT public.paylasim_olustur(
        9001, 9101, 'ha@test.local'
    ) = 1;

    ASSERT public.paylasim_olustur(
        9001, 9101, 'hb@test.local'
    ) = 2;

    ASSERT public.paylasim_olustur(
        9001, 9102, 'ha@test.local'
    ) = 3;
END
$$;

SET LOCAL app.kullanici_id = '9002';

DO $$
BEGIN
    ASSERT public.paylasim_olustur(
        9002, 9103, 'ha@test.local'
    ) = 4;
END
$$;

SELECT 'BASARILI 01: Dort paylasim olusturuldu';

SET LOCAL app.rol = 'hasta';
SET LOCAL app.kullanici_id = '9003';

DO $$
BEGIN
    ASSERT public.paylasim_goruntulendi(1);
END
$$;

SELECT 'BASARILI 02: Hasta kendi paylasimini goruntuleyebiliyor';

DO $$
BEGIN
    BEGIN
        PERFORM public.paylasim_goruntulendi(2);
        RAISE EXCEPTION 'Baska hastanin paylasimi kabul edildi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 03: Baska hastanin paylasimi engellendi';

DO $$
BEGIN
    BEGIN
        PERFORM public.paylasim_geri_al(1);
        RAISE EXCEPTION 'Hasta paylasimi geri alabildi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 04: Hasta paylasimi geri alamiyor';

SET LOCAL app.rol = 'hekim';
SET LOCAL app.kullanici_id = '9001';

DO $$
BEGIN
    ASSERT public.paylasim_geri_al(1);

    ASSERT (
        SELECT aktif_mi = FALSE
        FROM public.paylasim
        WHERE paylasim_id = 1
    );
END
$$;

SELECT 'BASARILI 05: Hekim kendi paylasimini geri alabiliyor';

DO $$
BEGIN
    ASSERT public.paylasim_geri_al(1) = FALSE;
END
$$;

SELECT 'BASARILI 06: Tekrar geri alma engellendi';

DO $$
BEGIN
    BEGIN
        PERFORM public.paylasim_geri_al(4);
        RAISE EXCEPTION 'Baska hekimin paylasimi geri alindi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 07: Baska hekimin paylasimi korunuyor';

DO $$
BEGIN
    BEGIN
        UPDATE public.paylasim
        SET aktif_mi = FALSE
        WHERE paylasim_id = 2;

        RAISE EXCEPTION 'Dogrudan guncelleme yapilabildi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 08: Denetimsiz dogrudan guncelleme engellendi';

DO $$
BEGIN
    BEGIN
        PERFORM public.paylasim_goruntulendi(2);
        RAISE EXCEPTION 'Hekim hasta fonksiyonuna eristi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 09: Hekim hasta fonksiyonunu kullanamiyor';

SET LOCAL app.rol = 'hasta';
SET LOCAL app.kullanici_id = '9003';

DO $$
BEGIN
    BEGIN
        PERFORM public.paylasim_goruntulendi(1);
        RAISE EXCEPTION 'Pasif paylasim goruntulendi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 10: Geri alinan paylasim goruntulenemiyor';

DO $$
BEGIN
    ASSERT NOT EXISTS (
        SELECT 1
        FROM public.hasta_paylasimlari()
        WHERE paylasim_id = 1
    );

    ASSERT (
        SELECT COUNT(*) = 2
        FROM public.hasta_paylasimlari()
    );
END
$$;

SELECT 'BASARILI 11: Hasta listeleme fonksiyonu uyumlu';

SET LOCAL app.kullanici_id = '9006';

DO $$
BEGIN
    BEGIN
        PERFORM public.paylasim_goruntulendi(1);
        RAISE EXCEPTION 'Pasif hasta kabul edildi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 12: Pasif hasta engellendi';

SET LOCAL app.rol = 'hekim';
SET LOCAL app.kullanici_id = '9005';

DO $$
BEGIN
    BEGIN
        PERFORM public.paylasim_geri_al(2);
        RAISE EXCEPTION 'Pasif hekim kabul edildi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 13: Pasif hekim engellendi';

SET LOCAL app.kullanici_id = '';

DO $$
BEGIN
    BEGIN
        PERFORM public.paylasim_geri_al(2);
        RAISE EXCEPTION 'Kimliksiz erisim kabul edildi';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
END
$$;

SELECT 'BASARILI 14: Kimliksiz erisim engellendi';

RESET ROLE;

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 1
        FROM public.denetim_kaydi
        WHERE islem_turu = 'paylasim_goruntuleme'
          AND ilgili_kayit_id = '1'
          AND kullanici_id = 9003
    );

    ASSERT (
        SELECT COUNT(*) = 1
        FROM public.denetim_kaydi
        WHERE islem_turu = 'paylasim_goruntuleme'
    );
END
$$;

SELECT 'BASARILI 15: Goruntuleme denetim kaydi dogru';

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 1
        FROM public.denetim_kaydi
        WHERE islem_turu = 'paylasim_geri_alma'
          AND ilgili_kayit_id = '1'
          AND kullanici_id = 9001
          AND eski_deger = '{"aktif_mi":true}'::JSONB
          AND yeni_deger = '{"aktif_mi":false}'::JSONB
    );

    ASSERT (
        SELECT COUNT(*) = 1
        FROM public.denetim_kaydi
        WHERE islem_turu = 'paylasim_geri_alma'
    );
END
$$;

SELECT 'BASARILI 16: Geri alma denetim kaydi dogru ve tekil';

ALTER TABLE public.denetim_kaydi
ADD CONSTRAINT test_denetim_hatasi
CHECK (islem_turu <> 'paylasim_geri_alma')
NOT VALID;

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'hekim';
SET LOCAL app.kullanici_id = '9001';

DO $$
BEGIN
    BEGIN
        PERFORM public.paylasim_geri_al(2);
        RAISE EXCEPTION 'Beklenen denetim hatasi olusmadi';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;

    ASSERT (
        SELECT aktif_mi = TRUE
        FROM public.paylasim
        WHERE paylasim_id = 2
    ), 'Denetim hatasina ragmen paylasim geri alindi';
END
$$;

SELECT 'BASARILI 17: Denetim hatasinda geri alma islemi rollback oldu';

RESET ROLE;

ALTER TABLE public.denetim_kaydi
DROP CONSTRAINT test_denetim_hatasi;

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 4
        FROM public.eposta_kuyrugu
    );

    ASSERT (
        SELECT COUNT(*) = 4
        FROM public.denetim_kaydi
        WHERE islem_turu = 'paylasim_olusturma'
    );
END
$$;

SELECT 'BASARILI 18: E-posta ve olusturma denetimleri korunuyor';

DO $$
BEGIN
    ASSERT NOT has_column_privilege(
        'uygulama', 'public.paylasim', 'aktif_mi', 'UPDATE'
    );

    ASSERT NOT has_table_privilege(
        'uygulama', 'public.denetim_kaydi', 'INSERT'
    );

    ASSERT NOT has_column_privilege(
        'paylasim_denetim_sahibi',
        'public.kullanici',
        'sifre_ozeti',
        'SELECT'
    );
END
$$;

SELECT 'BASARILI 19: En az yetki ilkesi korunuyor';

ROLLBACK;
