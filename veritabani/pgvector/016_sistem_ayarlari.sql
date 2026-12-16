BEGIN;

CREATE TABLE IF NOT EXISTS public.sistem_ayari (
    ayar_id SMALLINT PRIMARY KEY
        CHECK (ayar_id = 1),
    vektor_veritabani VARCHAR(20) NOT NULL
        CHECK (
            vektor_veritabani IN (
                'pgvector', 'qdrant'
            )
        )
);

INSERT INTO public.sistem_ayari (
    ayar_id,
    vektor_veritabani
)
VALUES (1, 'pgvector')
ON CONFLICT (ayar_id) DO NOTHING;


DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'sistem_ayar_sahibi'
    ) THEN
        CREATE ROLE sistem_ayar_sahibi
            NOLOGIN NOINHERIT NOSUPERUSER
            NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;
END
$$;

REVOKE ALL ON public.sistem_ayari
FROM PUBLIC, uygulama, uygulama_giris,
     uygulama_kimlik_giris;

GRANT USAGE ON SCHEMA public
TO sistem_ayar_sahibi;

GRANT SELECT
ON public.sistem_ayari
TO sistem_ayar_sahibi;

GRANT UPDATE (vektor_veritabani)
ON public.sistem_ayari
TO sistem_ayar_sahibi;

GRANT INSERT
ON public.denetim_kaydi
TO sistem_ayar_sahibi;

GRANT USAGE
ON SEQUENCE public.denetim_kaydi_kayit_id_seq
TO sistem_ayar_sahibi;

GRANT EXECUTE
ON FUNCTION public.hesap_oturum_id(TEXT)
TO sistem_ayar_sahibi;


CREATE OR REPLACE FUNCTION public.vektor_veritabani_oku()
RETURNS TEXT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_surum TEXT;
BEGIN
    PERFORM public.hesap_oturum_id();

    SELECT a.vektor_veritabani
    INTO STRICT v_surum
    FROM public.sistem_ayari a
    WHERE a.ayar_id = 1;

    RETURN v_surum;
END;
$$;


CREATE OR REPLACE FUNCTION public.vektor_veritabani_degistir(
    p_surum TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_yonetici_id INTEGER;
    v_eski_surum TEXT;
BEGIN
    v_yonetici_id := public.hesap_oturum_id(
        'yonetici'
    );

    IF p_surum IS NULL
       OR p_surum NOT IN ('pgvector', 'qdrant')
    THEN
        RAISE EXCEPTION 'Gecersiz veritabani secimi.'
            USING ERRCODE = '22023';
    END IF;

    SELECT a.vektor_veritabani
    INTO STRICT v_eski_surum
    FROM public.sistem_ayari a
    WHERE a.ayar_id = 1
    FOR UPDATE;

    IF v_eski_surum = p_surum THEN
        RETURN FALSE;
    END IF;

    UPDATE public.sistem_ayari
    SET vektor_veritabani = p_surum
    WHERE ayar_id = 1;

    INSERT INTO public.denetim_kaydi (
        islem_turu,
        tablo_adi,
        ilgili_kayit_id,
        eski_deger,
        yeni_deger,
        zaman,
        kullanici_id
    )
    VALUES (
        'vektor_veritabani_degistirme',
        'sistem_ayari',
        '1',
        jsonb_build_object(
            'vektor_veritabani', v_eski_surum
        ),
        jsonb_build_object(
            'vektor_veritabani', p_surum
        ),
        CURRENT_TIMESTAMP,
        v_yonetici_id
    );

    RETURN TRUE;
END;
$$;


ALTER FUNCTION public.vektor_veritabani_oku()
OWNER TO sistem_ayar_sahibi;

ALTER FUNCTION public.vektor_veritabani_degistir(TEXT)
OWNER TO sistem_ayar_sahibi;

REVOKE ALL ON FUNCTION
    public.vektor_veritabani_oku(),
    public.vektor_veritabani_degistir(TEXT)
FROM PUBLIC, uygulama_giris, uygulama_kimlik_giris;

GRANT EXECUTE ON FUNCTION
    public.vektor_veritabani_oku(),
    public.vektor_veritabani_degistir(TEXT)
TO uygulama;

COMMIT;
