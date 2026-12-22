-- Yalnizca izole test veritabaninda calistirin.
-- ALTER TABLE islemi denetim_kaydi tablosunda kilit alir.
-- Test islemleri ROLLBACK ile geri alinir.

BEGIN;

SET LOCAL plpgsql.check_asserts = on;

INSERT INTO public.kullanici (
    kullanici_id, ad_soyad, eposta,
    sifre_ozeti, rol, aktif_mi, olusturma_zamani
)
VALUES (
    9701, 'Test Hekim', 'denetim-hekim@test.local',
    'test', 'hekim', TRUE, NOW()
);

INSERT INTO public.sorgu (
    sorgu_id, sorgu_kaynagi, sonuc_sayisi, hekim_id
)
VALUES
    (9801, U&'y\00FCklenen', 10, 9701),
    (9802, U&'y\00FCklenen', 10, 9701),
    (9803, U&'y\00FCklenen', 10, 9701);

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'hekim';
SET LOCAL app.kullanici_id = '9701';

SELECT public.paylasim_olustur(
    9701, 9801, 'denetim-hasta@test.local'
);

RESET ROLE;

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 1
        FROM public.denetim_kaydi d
        JOIN public.kullanici k
          ON d.ilgili_kayit_id = k.kullanici_id::TEXT
        WHERE k.eposta = 'denetim-hasta@test.local'
          AND d.islem_turu = 'kullanici_olusturma'
          AND d.tablo_adi = 'kullanici'
          AND d.kullanici_id = 9701
          AND d.yeni_deger =
              '{"rol":"hasta","aktif_mi":true,"davetli_mi":true}'::JSONB
    );
END
$$;

SELECT 'BASARILI 01: Davetli hasta hesap denetimi dogru';

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'hekim';
SET LOCAL app.kullanici_id = '9701';

SELECT public.paylasim_olustur(
    9701, 9802, 'denetim-hasta@test.local'
);

RESET ROLE;

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 1
        FROM public.denetim_kaydi
        WHERE islem_turu = 'kullanici_olusturma'
          AND kullanici_id = 9701
    );

    ASSERT (
        SELECT COUNT(*) = 2
        FROM public.paylasim
        WHERE hekim_id = 9701
    );
END
$$;

SELECT 'BASARILI 02: Hesap denetimi tekrarlanmiyor';

SELECT set_config(
    'test.eposta_sayisi',
    (SELECT COUNT(*)::TEXT FROM public.eposta_kuyrugu),
    TRUE
);

SELECT set_config(
    'test.denetim_sayisi',
    (SELECT COUNT(*)::TEXT FROM public.denetim_kaydi),
    TRUE
);

ALTER TABLE public.denetim_kaydi
ADD CONSTRAINT test_paylasim_denetim_hatasi
CHECK (islem_turu <> 'paylasim_olusturma')
NOT VALID;

SET LOCAL ROLE uygulama;
SET LOCAL app.rol = 'hekim';
SET LOCAL app.kullanici_id = '9701';

DO $$
DECLARE
    v_kisit TEXT;
BEGIN
    BEGIN
        PERFORM public.paylasim_olustur(
            9701, 9803, 'rollback-hasta@test.local'
        );

        RAISE EXCEPTION 'Beklenen hata olusmadi';

    EXCEPTION WHEN check_violation THEN
        GET STACKED DIAGNOSTICS v_kisit = CONSTRAINT_NAME;

        ASSERT v_kisit = 'test_paylasim_denetim_hatasi';
    END;
END
$$;

RESET ROLE;

DO $$
BEGIN
    ASSERT NOT EXISTS (
        SELECT 1
        FROM public.kullanici
        WHERE eposta = 'rollback-hasta@test.local'
    );

    ASSERT NOT EXISTS (
        SELECT 1
        FROM public.paylasim
        WHERE sorgu_id = 9803
    );

    ASSERT (
        SELECT COUNT(*) = 1
        FROM public.denetim_kaydi
        WHERE islem_turu = 'kullanici_olusturma'
          AND kullanici_id = 9701
    );

    ASSERT (
        SELECT COUNT(*) =
            current_setting('test.eposta_sayisi')::BIGINT
        FROM public.eposta_kuyrugu
    );

    ASSERT (
        SELECT COUNT(*) =
            current_setting('test.denetim_sayisi')::BIGINT
        FROM public.denetim_kaydi
    );
END
$$;

SELECT 'BASARILI 03: Hesap, paylasim ve denetim rollback uyumlu';

ROLLBACK;
