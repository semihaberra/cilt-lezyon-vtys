BEGIN;

ALTER TABLE kullanici
    ALTER COLUMN sifre_ozeti DROP NOT NULL;

ALTER TABLE kullanici
    ADD COLUMN IF NOT EXISTS davet_token_ozeti TEXT;

ALTER TABLE kullanici
    ADD COLUMN IF NOT EXISTS davet_son_tarih TIMESTAMPTZ;

COMMIT;

BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'kullanici_yonetim_sahibi'
    ) THEN
        CREATE ROLE kullanici_yonetim_sahibi
            NOLOGIN NOINHERIT NOSUPERUSER
            NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public
TO kullanici_yonetim_sahibi;

GRANT SELECT (
    kullanici_id,
    ad_soyad,
    eposta,
    rol,
    aktif_mi,
    olusturma_zamani
)
ON public.kullanici
TO kullanici_yonetim_sahibi;

GRANT INSERT (
    ad_soyad,
    eposta,
    sifre_ozeti,
    rol,
    aktif_mi,
    olusturma_zamani
)
ON public.kullanici
TO kullanici_yonetim_sahibi;

GRANT UPDATE (aktif_mi)
ON public.kullanici
TO kullanici_yonetim_sahibi;

GRANT INSERT (
    islem_turu,
    tablo_adi,
    ilgili_kayit_id,
    eski_deger,
    yeni_deger,
    zaman,
    kullanici_id
)
ON public.denetim_kaydi
TO kullanici_yonetim_sahibi;

GRANT USAGE ON SEQUENCE
    public.kullanici_kullanici_id_seq,
    public.denetim_kaydi_kayit_id_seq
TO kullanici_yonetim_sahibi;

CREATE OR REPLACE FUNCTION public.yonetici_oturum_id()
RETURNS INTEGER
LANGUAGE plpgsql
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_id INTEGER;
BEGIN
    v_id := NULLIF(
        current_setting('app.kullanici_id', true), ''
    )::INTEGER;

    IF current_setting('app.rol', true)
        IS DISTINCT FROM 'yonetici'
        OR NOT EXISTS (
            SELECT 1
            FROM public.kullanici k
            WHERE k.kullanici_id = v_id
              AND k.rol = 'yonetici'
              AND k.aktif_mi = TRUE
        )
    THEN
        RAISE EXCEPTION 'Yetkisiz yonetici oturumu.'
            USING ERRCODE = '42501';
    END IF;

    RETURN v_id;
END
$$;

CREATE OR REPLACE FUNCTION public.kullanici_olustur(
    p_ad_soyad TEXT,
    p_eposta TEXT,
    p_sifre_ozeti TEXT,
    p_rol TEXT
)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_yonetici_id INTEGER;
    v_kullanici_id INTEGER;
    v_ad_soyad TEXT;
    v_eposta TEXT;
BEGIN
    v_yonetici_id := public.yonetici_oturum_id();

    v_ad_soyad := btrim(p_ad_soyad);
    v_eposta := lower(btrim(p_eposta));

    IF v_ad_soyad IS NULL
       OR v_ad_soyad = ''
       OR length(v_ad_soyad) > 255
    THEN
        RAISE EXCEPTION 'Gecersiz ad soyad.'
            USING ERRCODE = '22023';
    END IF;

    IF v_eposta IS NULL
       OR length(v_eposta) > 255
       OR v_eposta !~ '^[^@[:space:]]+@[^@[:space:]]+[.][^@[:space:]]+$'
    THEN
        RAISE EXCEPTION 'Gecersiz e-posta adresi.'
            USING ERRCODE = '22023';
    END IF;

    IF p_rol IS NULL
       OR p_rol NOT IN ('hekim', 'yonetici')
    THEN
        RAISE EXCEPTION 'Gecersiz kullanici rolu.'
            USING ERRCODE = '22023';
    END IF;

    IF p_sifre_ozeti IS NULL
       OR p_sifre_ozeti !~
          '^[$]2[aby][$](0[4-9]|[12][0-9]|3[01])[$][./A-Za-z0-9]{53}$'
    THEN
        RAISE EXCEPTION 'Gecersiz bcrypt sifre ozeti.'
            USING ERRCODE = '22023';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public.kullanici k
        WHERE lower(btrim(k.eposta)) = v_eposta
    )
    THEN
        RAISE EXCEPTION 'Bu e-posta adresi zaten kayitli.'
            USING ERRCODE = '23505';
    END IF;

    INSERT INTO public.kullanici (
        ad_soyad,
        eposta,
        sifre_ozeti,
        rol,
        aktif_mi,
        olusturma_zamani
    )
    VALUES (
        v_ad_soyad,
        v_eposta,
        p_sifre_ozeti,
        p_rol,
        TRUE,
        CURRENT_TIMESTAMP
    )
    RETURNING kullanici_id INTO v_kullanici_id;

    INSERT INTO public.denetim_kaydi (
        islem_turu,
        tablo_adi,
        ilgili_kayit_id,
        yeni_deger,
        zaman,
        kullanici_id
    )
    VALUES (
        'kullanici_olusturma',
        'kullanici',
        v_kullanici_id::TEXT,
        jsonb_build_object(
            'rol', p_rol,
            'aktif_mi', TRUE
        ),
        CURRENT_TIMESTAMP,
        v_yonetici_id
    );

    RETURN v_kullanici_id;
END
$$;

CREATE OR REPLACE FUNCTION public.kullanici_durum_degistir(
    p_kullanici_id INTEGER,
    p_aktif_mi BOOLEAN
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_yonetici_id INTEGER;
    v_eski_durum BOOLEAN;
BEGIN
    v_yonetici_id := public.yonetici_oturum_id();

    IF p_kullanici_id IS NULL
       OR p_aktif_mi IS NULL
    THEN
        RAISE EXCEPTION 'Gecersiz kullanici veya hesap durumu.'
            USING ERRCODE = '22023';
    END IF;

    SELECT k.aktif_mi
    INTO v_eski_durum
    FROM public.kullanici k
    WHERE k.kullanici_id = p_kullanici_id
      AND k.rol = 'hekim'
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Hekim hesabi bulunamadi veya islem yetkisiz.'
            USING ERRCODE = '42501';
    END IF;

    IF v_eski_durum = p_aktif_mi THEN
        RETURN FALSE;
    END IF;

    UPDATE public.kullanici k
    SET aktif_mi = p_aktif_mi
    WHERE k.kullanici_id = p_kullanici_id;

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
        'kullanici_durum_degistirme',
        'kullanici',
        p_kullanici_id::TEXT,
        jsonb_build_object(
            'aktif_mi', v_eski_durum
        ),
        jsonb_build_object(
            'aktif_mi', p_aktif_mi
        ),
        CURRENT_TIMESTAMP,
        v_yonetici_id
    );

    RETURN TRUE;
END
$$;

CREATE OR REPLACE FUNCTION public.kullanicilari_listele()
RETURNS TABLE (
    kullanici_id INTEGER,
    ad_soyad TEXT,
    eposta TEXT,
    rol TEXT,
    aktif_mi BOOLEAN,
    olusturma_zamani TIMESTAMPTZ
)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
BEGIN
    PERFORM public.yonetici_oturum_id();

    RETURN QUERY
    SELECT
        k.kullanici_id,
        k.ad_soyad::TEXT,
        k.eposta::TEXT,
        k.rol::TEXT,
        k.aktif_mi,
        k.olusturma_zamani
    FROM public.kullanici k
    ORDER BY k.kullanici_id;
END
$$;

ALTER FUNCTION public.yonetici_oturum_id()
OWNER TO kullanici_yonetim_sahibi;

ALTER FUNCTION public.kullanici_olustur(
    TEXT, TEXT, TEXT, TEXT
)
OWNER TO kullanici_yonetim_sahibi;

ALTER FUNCTION public.kullanici_durum_degistir(
    INTEGER, BOOLEAN
)
OWNER TO kullanici_yonetim_sahibi;

ALTER FUNCTION public.kullanicilari_listele()
OWNER TO kullanici_yonetim_sahibi;

REVOKE ALL ON FUNCTION public.yonetici_oturum_id()
FROM PUBLIC;

REVOKE ALL ON FUNCTION public.kullanici_olustur(
    TEXT, TEXT, TEXT, TEXT
)
FROM PUBLIC;

REVOKE ALL ON FUNCTION public.kullanici_durum_degistir(
    INTEGER, BOOLEAN
)
FROM PUBLIC;

REVOKE ALL ON FUNCTION public.kullanicilari_listele()
FROM PUBLIC;

GRANT EXECUTE ON FUNCTION public.kullanici_olustur(
    TEXT, TEXT, TEXT, TEXT
)
TO uygulama;

GRANT EXECUTE ON FUNCTION public.kullanici_durum_degistir(
    INTEGER, BOOLEAN
)
TO uygulama;

GRANT EXECUTE ON FUNCTION public.kullanicilari_listele()
TO uygulama;

COMMIT;
