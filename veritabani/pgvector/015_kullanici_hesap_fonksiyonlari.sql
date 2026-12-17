BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'hesap_fonksiyon_sahibi'
    ) THEN
        CREATE ROLE hesap_fonksiyon_sahibi
            NOLOGIN NOINHERIT NOSUPERUSER
            NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'uygulama_kimlik_giris'
    ) THEN
        CREATE ROLE uygulama_kimlik_giris
            LOGIN NOINHERIT NOSUPERUSER
            NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;

    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO uygulama_kimlik_giris',
        current_database()
    );
END
$$;

GRANT USAGE ON SCHEMA public
TO hesap_fonksiyon_sahibi, uygulama_kimlik_giris;

GRANT SELECT (
    kullanici_id,
    ad_soyad,
    eposta,
    rol,
    aktif_mi,
    sifre_ozeti,
    kvkk_onay_zamani
)
ON public.kullanici
TO hesap_fonksiyon_sahibi;

GRANT UPDATE (
    sifre_ozeti,
    kvkk_onay_zamani
)
ON public.kullanici
TO hesap_fonksiyon_sahibi;

GRANT INSERT
ON public.denetim_kaydi
TO hesap_fonksiyon_sahibi;

GRANT SELECT (
    kullanici_id,
    islem_turu,
    tablo_adi,
    ilgili_kayit_id
)
ON public.denetim_kaydi
TO hesap_fonksiyon_sahibi;

GRANT USAGE
ON SEQUENCE public.denetim_kaydi_kayit_id_seq
TO hesap_fonksiyon_sahibi;


CREATE OR REPLACE FUNCTION public.giris_bilgisi_oku(
    p_eposta TEXT
)
RETURNS TABLE (
    kullanici_id INTEGER,
    ad_soyad TEXT,
    rol TEXT,
    aktif_mi BOOLEAN,
    sifre_ozeti TEXT
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
    WITH eslesen AS (
        SELECT
            k.kullanici_id,
            k.ad_soyad::TEXT,
            k.rol::TEXT,
            k.aktif_mi,
            k.sifre_ozeti
        FROM public.kullanici k
        WHERE lower(btrim(k.eposta)) =
              lower(btrim(p_eposta))
    )
    SELECT e.*
    FROM eslesen e
    WHERE (SELECT count(*) FROM eslesen) = 1;
$$;


CREATE OR REPLACE FUNCTION public.hesap_oturum_id(
    p_rol TEXT DEFAULT NULL
)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_id INTEGER;
    v_rol TEXT;
BEGIN
    v_id := NULLIF(
        current_setting('app.kullanici_id', true),
        ''
    )::INTEGER;

    v_rol := current_setting('app.rol', true);

    IF NOT EXISTS (
        SELECT 1
        FROM public.kullanici k
        WHERE k.kullanici_id = v_id
          AND k.aktif_mi
          AND k.rol = v_rol
          AND (
              p_rol IS NULL
              OR k.rol = p_rol
          )
    ) THEN
        RAISE EXCEPTION 'Gecersiz veya yetkisiz oturum.'
            USING ERRCODE = '42501';
    END IF;

    RETURN v_id;
END;
$$;


CREATE OR REPLACE FUNCTION public.giris_kaydi_olustur(
    p_kullanici_id INTEGER,
    p_yontem TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
BEGIN
    IF p_yontem IS NULL
       OR p_yontem NOT IN ('sifre', 'google')
    THEN
        RAISE EXCEPTION 'Gecersiz giris yontemi.'
            USING ERRCODE = '22023';
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM public.kullanici k
        WHERE k.kullanici_id = p_kullanici_id
          AND k.aktif_mi
          AND (
              p_yontem <> 'sifre'
              OR k.sifre_ozeti IS NOT NULL
          )
    ) THEN
        RAISE EXCEPTION 'Giris kaydi olusturulamadi.'
            USING ERRCODE = '42501';
    END IF;

    INSERT INTO public.denetim_kaydi (
        islem_turu,
        tablo_adi,
        ilgili_kayit_id,
        yeni_deger,
        zaman,
        kullanici_id
    )
    VALUES (
        'giris',
        'kullanici',
        p_kullanici_id::TEXT,
        jsonb_build_object('yontem', p_yontem),
        CURRENT_TIMESTAMP,
        p_kullanici_id
    );

    RETURN TRUE;
END;
$$;


CREATE OR REPLACE FUNCTION public.kendi_sifre_ozetini_oku()
RETURNS TEXT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_id INTEGER;
    v_ozet TEXT;
BEGIN
    v_id := public.hesap_oturum_id();

    SELECT k.sifre_ozeti
    INTO v_ozet
    FROM public.kullanici k
    WHERE k.kullanici_id = v_id;

    RETURN v_ozet;
END;
$$;


CREATE OR REPLACE FUNCTION public.sifre_degistir(
    p_eski_ozet TEXT,
    p_yeni_ozet TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_id INTEGER;
    v_mevcut_ozet TEXT;
BEGIN
    v_id := public.hesap_oturum_id();

    IF p_yeni_ozet IS NULL
       OR p_yeni_ozet !~
          '^[$]2[aby][$](0[4-9]|[12][0-9]|3[01])[$][./A-Za-z0-9]{53}$'
    THEN
        RAISE EXCEPTION 'Gecersiz bcrypt sifre ozeti.'
            USING ERRCODE = '22023';
    END IF;

    SELECT k.sifre_ozeti
    INTO v_mevcut_ozet
    FROM public.kullanici k
    WHERE k.kullanici_id = v_id
      AND k.aktif_mi
    FOR UPDATE;

    IF NOT FOUND
       OR v_mevcut_ozet IS NULL
       OR p_eski_ozet IS DISTINCT FROM v_mevcut_ozet
    THEN
        RAISE EXCEPTION 'Sifre degistirme dogrulamasi basarisiz.'
            USING ERRCODE = '42501';
    END IF;

    IF p_yeni_ozet = v_mevcut_ozet THEN
        RETURN FALSE;
    END IF;

    UPDATE public.kullanici
    SET sifre_ozeti = p_yeni_ozet
    WHERE kullanici_id = v_id;

    INSERT INTO public.denetim_kaydi (
        islem_turu,
        tablo_adi,
        ilgili_kayit_id,
        yeni_deger,
        zaman,
        kullanici_id
    )
    VALUES (
        'sifre_degistirme',
        'kullanici',
        v_id::TEXT,
        jsonb_build_object('degistirildi', TRUE),
        CURRENT_TIMESTAMP,
        v_id
    );

    RETURN TRUE;
END;
$$;


CREATE OR REPLACE FUNCTION public.kvkk_onay_durumu()
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_id INTEGER;
    v_onay BOOLEAN;
BEGIN
    v_id := public.hesap_oturum_id('hasta');

    SELECT k.kvkk_onay_zamani IS NOT NULL
    INTO v_onay
    FROM public.kullanici k
    WHERE k.kullanici_id = v_id;

    RETURN v_onay;
END;
$$;


CREATE OR REPLACE FUNCTION public.kvkk_onayla()
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_id INTEGER;
BEGIN
    v_id := public.hesap_oturum_id('hasta');

    UPDATE public.kullanici
    SET kvkk_onay_zamani = CURRENT_TIMESTAMP
    WHERE kullanici_id = v_id
      AND aktif_mi
      AND kvkk_onay_zamani IS NULL;

    IF NOT FOUND THEN
        RETURN FALSE;
    END IF;

    INSERT INTO public.denetim_kaydi (
        islem_turu,
        tablo_adi,
        ilgili_kayit_id,
        yeni_deger,
        zaman,
        kullanici_id
    )
    VALUES (
        'kvkk_onayi',
        'kullanici',
        v_id::TEXT,
        jsonb_build_object('onaylandi', TRUE),
        CURRENT_TIMESTAMP,
        v_id
    );

    RETURN TRUE;
END;
$$;


CREATE OR REPLACE FUNCTION public.hesap_silme_talebi_olustur()
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_id INTEGER;
BEGIN
    v_id := public.hesap_oturum_id('hasta');

    PERFORM 1
    FROM public.kullanici k
    WHERE k.kullanici_id = v_id
      AND k.aktif_mi
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Gecersiz hasta hesabi.'
            USING ERRCODE = '42501';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public.denetim_kaydi d
        WHERE d.kullanici_id = v_id
          AND d.islem_turu = 'hesap_silme_talebi'
          AND d.tablo_adi = 'kullanici'
          AND d.ilgili_kayit_id = v_id::TEXT
    ) THEN
        RETURN FALSE;
    END IF;

    INSERT INTO public.denetim_kaydi (
        islem_turu,
        tablo_adi,
        ilgili_kayit_id,
        yeni_deger,
        zaman,
        kullanici_id
    )
    VALUES (
        'hesap_silme_talebi',
        'kullanici',
        v_id::TEXT,
        jsonb_build_object('durum', 'bekliyor'),
        CURRENT_TIMESTAMP,
        v_id
    );

    RETURN TRUE;
END;
$$;


DO $$
DECLARE
    f TEXT;
BEGIN
    FOREACH f IN ARRAY ARRAY[
        'giris_bilgisi_oku(TEXT)',
        'hesap_oturum_id(TEXT)',
        'giris_kaydi_olustur(INTEGER, TEXT)',
        'kendi_sifre_ozetini_oku()',
        'sifre_degistir(TEXT, TEXT)',
        'kvkk_onay_durumu()',
        'kvkk_onayla()',
        'hesap_silme_talebi_olustur()'
    ]
    LOOP
        EXECUTE format(
            'ALTER FUNCTION public.%s OWNER TO hesap_fonksiyon_sahibi',
            f
        );

        EXECUTE format(
            'REVOKE ALL ON FUNCTION public.%s FROM PUBLIC, uygulama, uygulama_giris, uygulama_kimlik_giris',
            f
        );
    END LOOP;
END
$$;

GRANT EXECUTE ON FUNCTION
    public.giris_bilgisi_oku(TEXT),
    public.giris_kaydi_olustur(INTEGER, TEXT)
TO uygulama_kimlik_giris;

GRANT EXECUTE ON FUNCTION
    public.kendi_sifre_ozetini_oku(),
    public.sifre_degistir(TEXT, TEXT),
    public.kvkk_onay_durumu(),
    public.kvkk_onayla(),
    public.hesap_silme_talebi_olustur()
TO uygulama;

GRANT EXECUTE ON FUNCTION public.kvkk_onay_durumu()
TO paylasim_okuma_sahibi, paylasim_denetim_sahibi;

DROP POLICY IF EXISTS paylasim_kvkk_kontrolu
ON public.paylasim;

CREATE POLICY paylasim_kvkk_kontrolu
ON public.paylasim
AS RESTRICTIVE
FOR SELECT
TO uygulama, paylasim_okuma_sahibi, paylasim_denetim_sahibi
USING (
    CASE
        WHEN current_setting('app.rol', true) = 'hasta'
        THEN public.kvkk_onay_durumu()
        ELSE TRUE
    END
);

DO $$
BEGIN
    IF to_regprocedure(
        'public.davet_kabul(text,text,boolean)'
    ) IS NOT NULL THEN

        REVOKE ALL ON FUNCTION
            public.davet_kabul(TEXT, TEXT, BOOLEAN)
        FROM PUBLIC, uygulama, uygulama_giris;

        GRANT EXECUTE ON FUNCTION
            public.davet_kabul(TEXT, TEXT, BOOLEAN)
        TO uygulama_kimlik_giris;

    END IF;
END
$$;

COMMIT;
