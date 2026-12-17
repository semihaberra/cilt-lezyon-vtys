
BEGIN;

CREATE OR REPLACE FUNCTION public.vektor_indeksi_olustur(
    p_model TEXT,
    p_tur TEXT,
    p_m INTEGER DEFAULT 16,
    p_ef_construction INTEGER DEFAULT 64,
    p_lists INTEGER DEFAULT 33
)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_model_id INTEGER;
    v_boyut INTEGER;
    v_model_sayisi BIGINT;
    v_satir_sayisi BIGINT;
    v_indeks_adi TEXT;
    v_tur TEXT;
BEGIN
    v_tur := LOWER(TRIM(p_tur));

    IF v_tur IS NULL OR v_tur NOT IN (
        'hnsw',
        'ivfflat',
        'halfvec'
    ) THEN
        RAISE EXCEPTION
            'Gecersiz indeks turu: %', p_tur;
    END IF;

    SELECT
        COUNT(*),
        MIN(model_id),
        MIN(vektor_boyutu)
    INTO
        v_model_sayisi,
        v_model_id,
        v_boyut
    FROM public.model
    WHERE LOWER(ad) = LOWER(TRIM(p_model));

    IF v_model_sayisi <> 1 THEN
        RAISE EXCEPTION
            'Model bulunamadi veya belirsiz: %', p_model;
    END IF;

    IF v_boyut <> 512 THEN
        RAISE EXCEPTION
            'Vektor boyutu 512 olmali.';
    END IF;

    LOCK TABLE public.goruntu_vektoru IN SHARE MODE;

    SELECT COUNT(*)
    INTO v_satir_sayisi
    FROM public.goruntu_vektoru
    WHERE model_id = v_model_id;

    IF v_satir_sayisi = 0 THEN
        RAISE EXCEPTION
            'Model icin once vektor yuklenmelidir.';
    END IF;

    IF v_tur IN ('hnsw', 'halfvec') THEN

        IF p_m IS NULL OR p_m NOT BETWEEN 2 AND 100 THEN
            RAISE EXCEPTION
                'm degeri 2-100 arasinda olmali.';
        END IF;

        IF p_ef_construction IS NULL
           OR p_ef_construction NOT BETWEEN 4 AND 1000
           OR p_ef_construction < 2 * p_m THEN
            RAISE EXCEPTION
                'Gecersiz ef_construction degeri.';
        END IF;

    END IF;

    IF v_tur = 'hnsw' THEN

        v_indeks_adi :=
            'hnsw_model_' || v_model_id;

        EXECUTE format(
            'CREATE INDEX %I
             ON public.goruntu_vektoru
             USING hnsw (vektor vector_cosine_ops)
             WITH (m = %s, ef_construction = %s)
             WHERE model_id = %s',
            v_indeks_adi,
            p_m,
            p_ef_construction,
            v_model_id
        );

    ELSIF v_tur = 'ivfflat' THEN

        IF p_lists IS NULL
           OR p_lists NOT BETWEEN 1 AND 32768 THEN
            RAISE EXCEPTION
                'Gecersiz lists degeri.';
        END IF;

        IF p_lists > v_satir_sayisi THEN
            RAISE EXCEPTION
                'lists degeri vektor sayisini asamaz.';
        END IF;

        v_indeks_adi :=
            'ivfflat_model_' || v_model_id;

        EXECUTE format(
            'CREATE INDEX %I
             ON public.goruntu_vektoru
             USING ivfflat (vektor vector_cosine_ops)
             WITH (lists = %s)
             WHERE model_id = %s',
            v_indeks_adi,
            p_lists,
            v_model_id
        );

    ELSE

        v_indeks_adi :=
            'hnsw_halfvec_model_' || v_model_id;

        EXECUTE format(
            'CREATE INDEX %I
             ON public.goruntu_vektoru
             USING hnsw (
                 (vektor::halfvec(512))
                 halfvec_cosine_ops
             )
             WITH (m = %s, ef_construction = %s)
             WHERE model_id = %s',
            v_indeks_adi,
            p_m,
            p_ef_construction,
            v_model_id
        );

    END IF;

    RETURN v_indeks_adi;
END;
$$;


CREATE OR REPLACE FUNCTION public.vektor_indeksi_sil(
    p_model TEXT,
    p_tur TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_model_id INTEGER;
    v_model_sayisi BIGINT;
    v_indeks_adi TEXT;
    v_tur TEXT;
    v_indeks_oid REGCLASS;
BEGIN
    v_tur := LOWER(TRIM(p_tur));

    IF v_tur IS NULL OR v_tur NOT IN (
        'hnsw',
        'ivfflat',
        'halfvec'
    ) THEN
        RAISE EXCEPTION
            'Gecersiz indeks turu: %', p_tur;
    END IF;

    SELECT
        COUNT(*),
        MIN(model_id)
    INTO
        v_model_sayisi,
        v_model_id
    FROM public.model
    WHERE LOWER(ad) = LOWER(TRIM(p_model));

    IF v_model_sayisi <> 1 THEN
        RAISE EXCEPTION
            'Model bulunamadi veya belirsiz: %', p_model;
    END IF;

    CASE v_tur

        WHEN 'hnsw' THEN
            v_indeks_adi :=
                'hnsw_model_' || v_model_id;

        WHEN 'ivfflat' THEN
            v_indeks_adi :=
                'ivfflat_model_' || v_model_id;

        WHEN 'halfvec' THEN
            v_indeks_adi :=
                'hnsw_halfvec_model_' || v_model_id;

    END CASE;

    v_indeks_oid := to_regclass(
        format('public.%I', v_indeks_adi)
    );

    IF v_indeks_oid IS NULL THEN
        RETURN FALSE;
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_catalog.pg_index
        WHERE indexrelid = v_indeks_oid
          AND indrelid =
              'public.goruntu_vektoru'::REGCLASS
    ) THEN
        RAISE EXCEPTION
            'Indeks beklenen tabloya ait degil.';
    END IF;

    EXECUTE format(
        'DROP INDEX public.%I',
        v_indeks_adi
    );

    RETURN TRUE;
END;
$$;


CREATE OR REPLACE FUNCTION public.vektor_indekslerini_listele()
RETURNS TABLE (
    indeks_adi TEXT,
    indeks_turu TEXT,
    boyut_byte BIGINT,
    boyut TEXT,
    tanim TEXT
)
LANGUAGE sql
SECURITY INVOKER
SET search_path = pg_catalog, public, pg_temp
AS $$
    SELECT
        c.relname::TEXT,
        a.amname::TEXT,
        pg_relation_size(c.oid),
        pg_size_pretty(pg_relation_size(c.oid)),
        pg_get_indexdef(c.oid)

    FROM pg_catalog.pg_index i

    JOIN pg_catalog.pg_class c
        ON i.indexrelid = c.oid

    JOIN pg_catalog.pg_am a
        ON c.relam = a.oid

    WHERE i.indrelid =
        'public.goruntu_vektoru'::REGCLASS

      AND a.amname IN (
          'hnsw',
          'ivfflat'
      )

    ORDER BY c.relname;
$$;


REVOKE ALL ON FUNCTION
    public.vektor_indeksi_olustur(
        TEXT, TEXT, INTEGER, INTEGER, INTEGER
    )
FROM PUBLIC;

REVOKE ALL ON FUNCTION
    public.vektor_indeksi_sil(TEXT, TEXT)
FROM PUBLIC;

REVOKE ALL ON FUNCTION
    public.vektor_indekslerini_listele()
FROM PUBLIC;

COMMIT;
