-- test_019_goruntu_dosya_yolu.sql
-- Yalnizca izole test veritabaninda calistirilmalidir.
-- Tum test verileri ROLLBACK ile geri alinir.

BEGIN;

SET LOCAL plpgsql.check_asserts = on;

INSERT INTO public.teshis (
    teshis_id, ad, kotu_huylu_mu
)
VALUES (
    'test019_teshis', 'Test 019', FALSE
);

INSERT INTO public.lezyon (
    lezyon_id, kotu_huylu, teshis_id
)
VALUES (
    'test019_L1', FALSE, 'test019_teshis'
);

-- TEST 1: Farkli dosya yollarina izin verilir.

INSERT INTO public.goruntu (
    goruntu_id, dosya_yolu, veri_seti, lezyon_id
)
VALUES
    ('test019_G1', 'test019/G1.jpg', 'ham10000', 'test019_L1'),
    ('test019_G2', 'test019/G2.jpg', 'ham10000', 'test019_L1');

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 2
        FROM public.goruntu
        WHERE lezyon_id = 'test019_L1'
    );
END
$$;

SELECT 'BASARILI 01: Benzersiz dosya yollari kabul edildi';

-- TEST 2: Farkli kimlikle ayni dosya yolu reddedilir.

DO $$
DECLARE
    v_kisit TEXT;
BEGIN
    BEGIN
        INSERT INTO public.goruntu (
            goruntu_id, dosya_yolu, veri_seti, lezyon_id
        )
        VALUES (
            'test019_G3',
            'test019/G1.jpg',
            'ham10000',
            'test019_L1'
        );

        RAISE EXCEPTION 'Beklenen benzersizlik hatasi olusmadi';

    EXCEPTION WHEN unique_violation THEN
        GET STACKED DIAGNOSTICS v_kisit = CONSTRAINT_NAME;

        ASSERT v_kisit = 'uq_goruntu_dosya_yolu';
    END;

    ASSERT NOT EXISTS (
        SELECT 1
        FROM public.goruntu
        WHERE goruntu_id = 'test019_G3'
    );
END
$$;

SELECT 'BASARILI 02: Tekrarlanan dosya yolu reddedildi';

-- TEST 3: UPDATE ile dosya yolu cakismasi engellenir.

DO $$
DECLARE
    v_kisit TEXT;
BEGIN
    BEGIN
        UPDATE public.goruntu
        SET dosya_yolu = 'test019/G1.jpg'
        WHERE goruntu_id = 'test019_G2';

        RAISE EXCEPTION 'Beklenen benzersizlik hatasi olusmadi';

    EXCEPTION WHEN unique_violation THEN
        GET STACKED DIAGNOSTICS v_kisit = CONSTRAINT_NAME;

        ASSERT v_kisit = 'uq_goruntu_dosya_yolu';
    END;

    ASSERT (
        SELECT dosya_yolu = 'test019/G2.jpg'
        FROM public.goruntu
        WHERE goruntu_id = 'test019_G2'
    );
END
$$;

SELECT 'BASARILI 03: Cakisan guncelleme engellendi';

-- TEST 4: Mevcut tekrar yukleme davranisi korunur.

INSERT INTO public.goruntu (
    goruntu_id, dosya_yolu, veri_seti, lezyon_id
)
VALUES (
    'test019_G1',
    'test019/G1.jpg',
    'ham10000',
    'test019_L1'
)
ON CONFLICT (goruntu_id) DO NOTHING;

DO $$
BEGIN
    ASSERT (
        SELECT COUNT(*) = 2
        FROM public.goruntu
        WHERE lezyon_id = 'test019_L1'
    );
END
$$;

SELECT 'BASARILI 04: Tekrar yukleme davranisi korundu';

-- TEST 5: Cakisma halinde islem geri alinir.

DO $$
DECLARE
    v_kisit TEXT;
BEGIN
    BEGIN
        INSERT INTO public.goruntu (
            goruntu_id, dosya_yolu, veri_seti, lezyon_id
        )
        VALUES (
            'test019_G4',
            'test019/G4.jpg',
            'ham10000',
            'test019_L1'
        );

        INSERT INTO public.goruntu (
            goruntu_id, dosya_yolu, veri_seti, lezyon_id
        )
        VALUES (
            'test019_G5',
            'test019/G1.jpg',
            'ham10000',
            'test019_L1'
        );

        RAISE EXCEPTION 'Beklenen benzersizlik hatasi olusmadi';

    EXCEPTION WHEN unique_violation THEN
        GET STACKED DIAGNOSTICS v_kisit = CONSTRAINT_NAME;

        ASSERT v_kisit = 'uq_goruntu_dosya_yolu';
    END;

    ASSERT NOT EXISTS (
        SELECT 1
        FROM public.goruntu
        WHERE goruntu_id IN ('test019_G4', 'test019_G5')
    );
END
$$;

SELECT 'BASARILI 05: Cakisma sonrasi rollback dogru';

SELECT 'TUM TESTLER GECTI (5/5)';

ROLLBACK;
