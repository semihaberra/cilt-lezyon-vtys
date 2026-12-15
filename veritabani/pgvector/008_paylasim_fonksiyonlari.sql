
BEGIN;

CREATE OR REPLACE FUNCTION public.paylasim_olustur(
    p_hekim_id INTEGER,
    p_sorgu_id BIGINT,
    p_hasta_eposta TEXT,
    p_hekim_notu TEXT DEFAULT NULL,
    p_kontrol_onerisi TEXT DEFAULT NULL,
    p_hasta_ad_soyad TEXT DEFAULT NULL
)
RETURNS BIGINT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_oturum_id INTEGER;
    v_hasta_id INTEGER;
    v_hasta_rol TEXT;
    v_hasta_aktif BOOLEAN;
    v_eposta TEXT;
    v_paylasim_id BIGINT;
BEGIN
    v_oturum_id :=
        NULLIF(
            current_setting('app.kullanici_id', TRUE),
            ''
        )::INTEGER;

    IF v_oturum_id IS DISTINCT FROM p_hekim_id THEN
        RAISE EXCEPTION 'Yetkisiz paylasim istegi.'
            USING ERRCODE = '42501';
    END IF;

    PERFORM 1
    FROM public.kullanici
    WHERE kullanici_id = p_hekim_id
      AND rol = 'hekim'
      AND aktif_mi = TRUE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Aktif hekim hesabi bulunamadi.'
            USING ERRCODE = '42501';
    END IF;

    PERFORM 1
    FROM public.sorgu
    WHERE sorgu_id = p_sorgu_id
      AND hekim_id = p_hekim_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Sorgu bu hekime ait degil.'
            USING ERRCODE = '42501';
    END IF;

    v_eposta := LOWER(BTRIM(p_hasta_eposta));

    IF v_eposta IS NULL
       OR LENGTH(v_eposta) > 255
       OR v_eposta NOT LIKE '%@%.%' THEN
        RAISE EXCEPTION 'Gecersiz hasta e-posta adresi.';
    END IF;

    SELECT kullanici_id, rol, aktif_mi
    INTO v_hasta_id, v_hasta_rol, v_hasta_aktif
    FROM public.kullanici
    WHERE LOWER(eposta) = v_eposta
    LIMIT 1
    FOR UPDATE;

    IF FOUND THEN
        IF v_hasta_rol <> 'hasta'
           OR v_hasta_aktif IS DISTINCT FROM TRUE THEN
            RAISE EXCEPTION
                'Bu e-posta adresi paylasim icin uygun degil.';
        END IF;
    ELSE
        INSERT INTO public.kullanici (
            ad_soyad,
            eposta,
            sifre_ozeti,
            rol,
            aktif_mi,
            olusturma_zamani,
            davet_token_ozeti,
            davet_son_tarih
        )
        VALUES (
            COALESCE(
                NULLIF(BTRIM(p_hasta_ad_soyad), ''),
                'Davetli Hasta'
            ),
            v_eposta,
            NULL,
            'hasta',
            TRUE,
            CURRENT_TIMESTAMP,
            NULL,
            NULL
        )
        RETURNING kullanici_id INTO v_hasta_id;
    END IF;

    INSERT INTO public.paylasim (
        hekim_notu,
        kontrol_onerisi,
        paylasim_zamani,
        aktif_mi,
        sorgu_id,
        hasta_id,
        hekim_id
    )
    VALUES (
        p_hekim_notu,
        p_kontrol_onerisi,
        CURRENT_TIMESTAMP,
        TRUE,
        p_sorgu_id,
        v_hasta_id,
        p_hekim_id
    )
    RETURNING paylasim_id INTO v_paylasim_id;

    INSERT INTO public.denetim_kaydi (
        islem_turu,
        tablo_adi,
        ilgili_kayit_id,
        yeni_deger,
        zaman,
        kullanici_id
    )
    VALUES (
        'paylasim_olusturma',
        'paylasim',
        v_paylasim_id::TEXT,
        jsonb_build_object(
            'paylasim_id', v_paylasim_id,
            'sorgu_id', p_sorgu_id,
            'hasta_id', v_hasta_id,
            'hekim_id', p_hekim_id
        ),
        CURRENT_TIMESTAMP,
        p_hekim_id
    );

    RETURN v_paylasim_id;
END;
$$;

REVOKE ALL ON FUNCTION public.paylasim_olustur(
    INTEGER, BIGINT, TEXT, TEXT, TEXT, TEXT
) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION public.paylasim_olustur(
    INTEGER, BIGINT, TEXT, TEXT, TEXT, TEXT
) TO uygulama;


ALTER FUNCTION public.paylasim_olustur(INTEGER, BIGINT, TEXT, TEXT, TEXT, TEXT)
OWNER TO paylasim_fonksiyon_sahibi;


COMMIT;

BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'paylasim_okuma_sahibi'
    ) THEN
        CREATE ROLE paylasim_okuma_sahibi
            NOLOGIN NOINHERIT NOSUPERUSER
            NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public
TO paylasim_okuma_sahibi;

GRANT SELECT (
    kullanici_id,
    ad_soyad,
    eposta,
    rol,
    aktif_mi
)
ON public.kullanici
TO paylasim_okuma_sahibi;

GRANT SELECT ON public.paylasim
TO paylasim_okuma_sahibi;

GRANT SELECT ON public.v_hasta_paylasim_ozeti
TO paylasim_okuma_sahibi;

DROP POLICY IF EXISTS po_paylasim_okuma
ON public.paylasim;

CREATE POLICY po_paylasim_okuma
ON public.paylasim
FOR SELECT
TO paylasim_okuma_sahibi
USING (
    (
        current_setting('app.rol', true) = 'hekim'
        AND hekim_id =
            NULLIF(current_setting('app.kullanici_id', true), '')::INTEGER
    )
    OR
    (
        current_setting('app.rol', true) = 'hasta'
        AND aktif_mi = TRUE
        AND hasta_id =
            NULLIF(current_setting('app.kullanici_id', true), '')::INTEGER
    )
);

CREATE OR REPLACE FUNCTION public.hekim_paylasimlari()
RETURNS TABLE (
    paylasim_id BIGINT,
    sorgu_id BIGINT,
    hekim_id INTEGER,
    hasta_id INTEGER,
    hasta_eposta TEXT,
    hekim_notu TEXT,
    kontrol_onerisi TEXT,
    paylasim_zamani TIMESTAMPTZ,
    aktif_mi BOOLEAN
)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_id INTEGER;
BEGIN
    v_id := NULLIF(
        current_setting('app.kullanici_id', true), ''
    )::INTEGER;

    IF current_setting('app.rol', true)
        IS DISTINCT FROM 'hekim'
        OR NOT EXISTS (
            SELECT 1
            FROM public.kullanici k
            WHERE k.kullanici_id = v_id
              AND k.rol = 'hekim'
              AND k.aktif_mi = TRUE
        )
    THEN
        RAISE EXCEPTION 'Yetkisiz hekim oturumu.'
            USING ERRCODE = '42501';
    END IF;

    RETURN QUERY
    SELECT
        p.paylasim_id,
        p.sorgu_id,
        p.hekim_id,
        p.hasta_id,
        k.eposta::TEXT,
        p.hekim_notu,
        p.kontrol_onerisi,
        p.paylasim_zamani,
        p.aktif_mi
    FROM public.paylasim p
    JOIN public.kullanici k
        ON k.kullanici_id = p.hasta_id
    WHERE p.hekim_id = v_id
    ORDER BY
        p.paylasim_zamani DESC,
        p.paylasim_id DESC;
END
$$;

CREATE OR REPLACE FUNCTION public.hasta_paylasimlari()
RETURNS TABLE (
    paylasim_id BIGINT,
    hasta_id INTEGER,
    hekim_id INTEGER,
    hekim_adi TEXT,
    hekim_notu TEXT,
    kontrol_onerisi TEXT,
    paylasim_zamani TIMESTAMPTZ
)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_id INTEGER;
BEGIN
    v_id := NULLIF(
        current_setting('app.kullanici_id', true), ''
    )::INTEGER;

    IF current_setting('app.rol', true)
        IS DISTINCT FROM 'hasta'
        OR NOT EXISTS (
            SELECT 1
            FROM public.kullanici k
            WHERE k.kullanici_id = v_id
              AND k.rol = 'hasta'
              AND k.aktif_mi = TRUE
        )
    THEN
        RAISE EXCEPTION 'Yetkisiz hasta oturumu.'
            USING ERRCODE = '42501';
    END IF;

    RETURN QUERY
    SELECT
        p.paylasim_id,
        p.hasta_id,
        p.hekim_id,
        k.ad_soyad::TEXT,
        p.hekim_notu,
        p.kontrol_onerisi,
        p.paylasim_zamani
    FROM public.v_hasta_paylasim_ozeti p
    JOIN public.kullanici k
        ON k.kullanici_id = p.hekim_id
    WHERE p.hasta_id = v_id
    ORDER BY
        p.paylasim_zamani DESC,
        p.paylasim_id DESC;
END
$$;

ALTER FUNCTION public.hekim_paylasimlari()
OWNER TO paylasim_okuma_sahibi;

ALTER FUNCTION public.hasta_paylasimlari()
OWNER TO paylasim_okuma_sahibi;

REVOKE ALL ON FUNCTION public.hekim_paylasimlari()
FROM PUBLIC;

REVOKE ALL ON FUNCTION public.hasta_paylasimlari()
FROM PUBLIC;

GRANT EXECUTE ON FUNCTION public.hekim_paylasimlari()
TO uygulama;

GRANT EXECUTE ON FUNCTION public.hasta_paylasimlari()
TO uygulama;

COMMIT;

BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'paylasim_denetim_sahibi'
    ) THEN
        CREATE ROLE paylasim_denetim_sahibi
            NOLOGIN NOINHERIT NOSUPERUSER
            NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public
TO paylasim_denetim_sahibi;

GRANT SELECT (kullanici_id, rol, aktif_mi)
ON public.kullanici
TO paylasim_denetim_sahibi;

GRANT SELECT (paylasim_id, hekim_id, hasta_id, aktif_mi)
ON public.paylasim
TO paylasim_denetim_sahibi;

GRANT UPDATE (aktif_mi)
ON public.paylasim
TO paylasim_denetim_sahibi;

GRANT INSERT ON public.denetim_kaydi
TO paylasim_denetim_sahibi;

GRANT USAGE ON SEQUENCE public.denetim_kaydi_kayit_id_seq
TO paylasim_denetim_sahibi;

DROP POLICY IF EXISTS pd_paylasim_okuma
ON public.paylasim;

CREATE POLICY pd_paylasim_okuma
ON public.paylasim
FOR SELECT
TO paylasim_denetim_sahibi
USING (
    (
        current_setting('app.rol', true) = 'hekim'
        AND hekim_id = NULLIF(
            current_setting('app.kullanici_id', true), ''
        )::INTEGER
    )
    OR
    (
        current_setting('app.rol', true) = 'hasta'
        AND aktif_mi = TRUE
        AND hasta_id = NULLIF(
            current_setting('app.kullanici_id', true), ''
        )::INTEGER
    )
);

DROP POLICY IF EXISTS pd_paylasim_guncelleme
ON public.paylasim;

CREATE POLICY pd_paylasim_guncelleme
ON public.paylasim
FOR UPDATE
TO paylasim_denetim_sahibi
USING (
    current_setting('app.rol', true) = 'hekim'
    AND aktif_mi = TRUE
    AND hekim_id = NULLIF(
        current_setting('app.kullanici_id', true), ''
    )::INTEGER
)
WITH CHECK (
    current_setting('app.rol', true) = 'hekim'
    AND aktif_mi = FALSE
    AND hekim_id = NULLIF(
        current_setting('app.kullanici_id', true), ''
    )::INTEGER
);

CREATE OR REPLACE FUNCTION public.paylasim_geri_al(
    p_paylasim_id BIGINT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_id INTEGER;
BEGIN
    v_id := NULLIF(
        current_setting('app.kullanici_id', true), ''
    )::INTEGER;

    IF current_setting('app.rol', true)
        IS DISTINCT FROM 'hekim'
        OR NOT EXISTS (
            SELECT 1
            FROM public.kullanici k
            WHERE k.kullanici_id = v_id
              AND k.rol = 'hekim'
              AND k.aktif_mi = TRUE
        )
    THEN
        RAISE EXCEPTION 'Yetkisiz hekim oturumu.'
            USING ERRCODE = '42501';
    END IF;

    UPDATE public.paylasim p
    SET aktif_mi = FALSE
    WHERE p.paylasim_id = p_paylasim_id
      AND p.hekim_id = v_id
      AND p.aktif_mi = TRUE;

    IF NOT FOUND THEN
        IF EXISTS (
            SELECT 1
            FROM public.paylasim p
            WHERE p.paylasim_id = p_paylasim_id
              AND p.hekim_id = v_id
              AND p.aktif_mi = FALSE
        )
        THEN
            RETURN FALSE;
        END IF;

        RAISE EXCEPTION 'Paylasim bulunamadi veya yetkisiz istek.'
            USING ERRCODE = '42501';
    END IF;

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
        'paylasim_geri_alma',
        'paylasim',
        p_paylasim_id::TEXT,
        jsonb_build_object('aktif_mi', TRUE),
        jsonb_build_object('aktif_mi', FALSE),
        CURRENT_TIMESTAMP,
        v_id
    );

    RETURN TRUE;
END
$$;

CREATE OR REPLACE FUNCTION public.paylasim_goruntulendi(
    p_paylasim_id BIGINT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_id INTEGER;
BEGIN
    v_id := NULLIF(
        current_setting('app.kullanici_id', true), ''
    )::INTEGER;

    IF current_setting('app.rol', true)
        IS DISTINCT FROM 'hasta'
        OR NOT EXISTS (
            SELECT 1
            FROM public.kullanici k
            WHERE k.kullanici_id = v_id
              AND k.rol = 'hasta'
              AND k.aktif_mi = TRUE
        )
    THEN
        RAISE EXCEPTION 'Yetkisiz hasta oturumu.'
            USING ERRCODE = '42501';
    END IF;

    INSERT INTO public.denetim_kaydi (
        islem_turu,
        tablo_adi,
        ilgili_kayit_id,
        zaman,
        kullanici_id
    )
    SELECT
        'paylasim_goruntuleme',
        'paylasim',
        p.paylasim_id::TEXT,
        CURRENT_TIMESTAMP,
        v_id
    FROM public.paylasim p
    WHERE p.paylasim_id = p_paylasim_id
      AND p.hasta_id = v_id
      AND p.aktif_mi = TRUE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Paylasim bulunamadi veya yetkisiz istek.'
            USING ERRCODE = '42501';
    END IF;

    RETURN TRUE;
END
$$;

ALTER FUNCTION public.paylasim_geri_al(BIGINT)
OWNER TO paylasim_denetim_sahibi;

ALTER FUNCTION public.paylasim_goruntulendi(BIGINT)
OWNER TO paylasim_denetim_sahibi;

REVOKE ALL ON FUNCTION public.paylasim_geri_al(BIGINT)
FROM PUBLIC;

REVOKE ALL ON FUNCTION public.paylasim_goruntulendi(BIGINT)
FROM PUBLIC;

GRANT EXECUTE ON FUNCTION public.paylasim_geri_al(BIGINT)
TO uygulama;

GRANT EXECUTE ON FUNCTION public.paylasim_goruntulendi(BIGINT)
TO uygulama;

REVOKE UPDATE ON public.paylasim
FROM uygulama;

REVOKE UPDATE (aktif_mi) ON public.paylasim
FROM uygulama;

COMMIT;
