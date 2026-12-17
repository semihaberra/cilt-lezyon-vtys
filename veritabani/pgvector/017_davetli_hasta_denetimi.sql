-- FR-67: Bu migration, 008_paylasim_fonksiyonlari.sql
-- dosyasindaki paylasim_olustur fonksiyonunun yerini alir.
-- Fonksiyonun 017 surumundeki guncel tanimi bu dosyadadir.
-- Gelecekteki davranis degisiklikleri yeni migration ile yapilmalidir.
-- Yalnizca 008 dosyasinin degistirilmesi yeterli degildir.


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
            v_hasta_id::TEXT,
            jsonb_build_object(
                'rol', 'hasta',
                'aktif_mi', TRUE,
                'davetli_mi', TRUE
            ),
            CURRENT_TIMESTAMP,
            p_hekim_id
        );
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
