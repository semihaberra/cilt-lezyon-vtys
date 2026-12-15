BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'uygulama'
    ) THEN
        CREATE ROLE uygulama NOLOGIN;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'uygulama_giris'
    ) THEN
        CREATE ROLE uygulama_giris
            LOGIN
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOREPLICATION
            NOBYPASSRLS;
    END IF;
END
$$;

ALTER ROLE uygulama
    NOLOGIN NOSUPERUSER
    NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

ALTER ROLE uygulama_giris
    LOGIN NOSUPERUSER
    NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;

GRANT uygulama TO uygulama_giris;

GRANT CONNECT ON DATABASE vtys
TO uygulama_giris;

REVOKE ALL ON ALL TABLES IN SCHEMA public
FROM uygulama;

REVOKE ALL ON ALL SEQUENCES IN SCHEMA public
FROM uygulama;

GRANT USAGE ON SCHEMA public
TO uygulama;

GRANT SELECT ON
    kaynak_hasta,
    lezyon,
    goruntu,
    teshis,
    anatomik_bolge,
    model,
    goruntu_vektoru
TO uygulama;

GRANT SELECT, INSERT ON sorgu
TO uygulama;

GRANT SELECT, INSERT ON sorgu_sonucu
TO uygulama;

GRANT UPDATE (ilgili_mi) ON sorgu_sonucu
TO uygulama;

GRANT SELECT, INSERT ON geri_bildirim
TO uygulama;

GRANT UPDATE (faydali_mi, yorum) ON geri_bildirim
TO uygulama;

GRANT SELECT ON paylasim
TO uygulama;

GRANT UPDATE (aktif_mi) ON paylasim
TO uygulama;

GRANT SELECT ON v_hasta_paylasim_ozeti
TO uygulama;

DO $$
DECLARE
    seq_name TEXT;
    tablo TEXT;
    kolon TEXT;
BEGIN
    FOR tablo, kolon IN
        SELECT * FROM (VALUES
            ('sorgu', 'sorgu_id'),
            ('geri_bildirim', 'geribildirim_id'),
            ('paylasim', 'paylasim_id')
        ) AS x(tablo, kolon)
    LOOP
        SELECT pg_get_serial_sequence(
            'public.' || tablo, kolon
        ) INTO seq_name;

        IF seq_name IS NOT NULL THEN
            EXECUTE format(
                'GRANT USAGE ON SEQUENCE %s TO uygulama',
                seq_name
            );
        END IF;
    END LOOP;
END
$$;

DO $$
DECLARE
    tablo TEXT;
BEGIN
    FOREACH tablo IN ARRAY ARRAY[
        'kaynak_hasta',
        'lezyon',
        'goruntu',
        'teshis',
        'anatomik_bolge',
        'model',
        'goruntu_vektoru'
    ]
    LOOP
        EXECUTE format(
            'ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',
            tablo
        );

        EXECUTE format(
            'DROP POLICY IF EXISTS klinik_okuma ON public.%I',
            tablo
        );

        EXECUTE format(
            'CREATE POLICY klinik_okuma ON public.%I
             FOR SELECT TO uygulama
             USING (
                 current_setting(''app.rol'', true)
                 IN (''hekim'', ''yonetici'')
             )',
            tablo
        );
    END LOOP;
END
$$;

ALTER TABLE sorgu
ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS sorgu_okuma ON sorgu;
DROP POLICY IF EXISTS sorgu_ekleme ON sorgu;

CREATE POLICY sorgu_okuma
ON sorgu
FOR SELECT
TO uygulama
USING (
    current_setting('app.rol', true) = 'yonetici'
    OR (
        current_setting('app.rol', true) = 'hekim'
        AND hekim_id =
            NULLIF(
                current_setting('app.kullanici_id', true),
                ''
            )::INTEGER
    )
);

CREATE POLICY sorgu_ekleme
ON sorgu
FOR INSERT
TO uygulama
WITH CHECK (
    current_setting('app.rol', true) = 'hekim'
    AND hekim_id =
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
);

ALTER TABLE sorgu_sonucu
ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS sorgu_sonucu_okuma
ON sorgu_sonucu;

DROP POLICY IF EXISTS sorgu_sonucu_ekleme
ON sorgu_sonucu;

DROP POLICY IF EXISTS sorgu_sonucu_guncelleme
ON sorgu_sonucu;

CREATE POLICY sorgu_sonucu_okuma
ON sorgu_sonucu
FOR SELECT
TO uygulama
USING (
    current_setting('app.rol', true) = 'yonetici'
    OR (
        current_setting('app.rol', true) = 'hekim'
        AND EXISTS (
            SELECT 1
            FROM sorgu s
            WHERE s.sorgu_id = sorgu_sonucu.sorgu_id
              AND s.hekim_id =
                NULLIF(
                    current_setting('app.kullanici_id', true),
                    ''
                )::INTEGER
        )
    )
);

CREATE POLICY sorgu_sonucu_ekleme
ON sorgu_sonucu
FOR INSERT
TO uygulama
WITH CHECK (
    current_setting('app.rol', true) = 'hekim'
    AND EXISTS (
        SELECT 1
        FROM sorgu s
        WHERE s.sorgu_id = sorgu_sonucu.sorgu_id
          AND s.hekim_id =
            NULLIF(
                current_setting('app.kullanici_id', true),
                ''
            )::INTEGER
    )
);

CREATE POLICY sorgu_sonucu_guncelleme
ON sorgu_sonucu
FOR UPDATE
TO uygulama
USING (
    current_setting('app.rol', true) = 'hekim'
    AND EXISTS (
        SELECT 1 FROM sorgu s
        WHERE s.sorgu_id = sorgu_sonucu.sorgu_id
          AND s.hekim_id =
            NULLIF(
                current_setting('app.kullanici_id', true),
                ''
            )::INTEGER
    )
)
WITH CHECK (
    current_setting('app.rol', true) = 'hekim'
    AND EXISTS (
        SELECT 1 FROM sorgu s
        WHERE s.sorgu_id = sorgu_sonucu.sorgu_id
          AND s.hekim_id =
            NULLIF(
                current_setting('app.kullanici_id', true),
                ''
            )::INTEGER
    )
);

ALTER TABLE geri_bildirim
ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS geri_bildirim_okuma
ON geri_bildirim;

DROP POLICY IF EXISTS geri_bildirim_ekleme
ON geri_bildirim;

DROP POLICY IF EXISTS geri_bildirim_guncelleme
ON geri_bildirim;

CREATE POLICY geri_bildirim_okuma
ON geri_bildirim
FOR SELECT
TO uygulama
USING (
    current_setting('app.rol', true) = 'yonetici'
    OR (
        current_setting('app.rol', true) = 'hekim'
        AND hekim_id =
            NULLIF(
                current_setting('app.kullanici_id', true),
                ''
            )::INTEGER
        AND EXISTS (
            SELECT 1 FROM sorgu s
            WHERE s.sorgu_id = geri_bildirim.sorgu_id
              AND s.hekim_id = geri_bildirim.hekim_id
        )
    )
);

CREATE POLICY geri_bildirim_ekleme
ON geri_bildirim
FOR INSERT
TO uygulama
WITH CHECK (
    current_setting('app.rol', true) = 'hekim'
    AND hekim_id =
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
    AND EXISTS (
        SELECT 1 FROM sorgu s
        WHERE s.sorgu_id = geri_bildirim.sorgu_id
          AND s.hekim_id = geri_bildirim.hekim_id
    )
);

CREATE POLICY geri_bildirim_guncelleme
ON geri_bildirim
FOR UPDATE
TO uygulama
USING (
    current_setting('app.rol', true) = 'hekim'
    AND hekim_id =
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
    AND EXISTS (
        SELECT 1 FROM sorgu s
        WHERE s.sorgu_id = geri_bildirim.sorgu_id
          AND s.hekim_id = geri_bildirim.hekim_id
    )
)
WITH CHECK (
    current_setting('app.rol', true) = 'hekim'
    AND hekim_id =
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
    AND EXISTS (
        SELECT 1 FROM sorgu s
        WHERE s.sorgu_id = geri_bildirim.sorgu_id
          AND s.hekim_id = geri_bildirim.hekim_id
    )
);

ALTER TABLE paylasim
ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS paylasim_okuma
ON paylasim;

DROP POLICY IF EXISTS paylasim_ekleme
ON paylasim;

DROP POLICY IF EXISTS paylasim_guncelleme
ON paylasim;

CREATE POLICY paylasim_okuma
ON paylasim
FOR SELECT
TO uygulama
USING (
    (
        current_setting('app.rol', true) = 'hekim'
        AND hekim_id =
            NULLIF(
                current_setting('app.kullanici_id', true),
                ''
            )::INTEGER
    )
    OR
    (
        current_setting('app.rol', true) = 'hasta'
        AND aktif_mi = TRUE
        AND hasta_id =
            NULLIF(
                current_setting('app.kullanici_id', true),
                ''
            )::INTEGER
    )
);

CREATE POLICY paylasim_ekleme
ON paylasim
FOR INSERT
TO uygulama
WITH CHECK (
    current_setting('app.rol', true) = 'hekim'
    AND hekim_id =
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
    AND EXISTS (
        SELECT 1 FROM sorgu s
        WHERE s.sorgu_id = paylasim.sorgu_id
          AND s.hekim_id = paylasim.hekim_id
    )
);

CREATE POLICY paylasim_guncelleme
ON paylasim
FOR UPDATE
TO uygulama
USING (
    current_setting('app.rol', true) = 'hekim'
    AND hekim_id =
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
)
WITH CHECK (
    current_setting('app.rol', true) = 'hekim'
    AND hekim_id =
        NULLIF(
            current_setting('app.kullanici_id', true),
            ''
        )::INTEGER
);

COMMIT;


BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_roles
        WHERE rolname = 'paylasim_fonksiyon_sahibi'
    ) THEN
        CREATE ROLE paylasim_fonksiyon_sahibi
            NOLOGIN NOINHERIT NOBYPASSRLS;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public
TO paylasim_fonksiyon_sahibi;

GRANT SELECT, INSERT, UPDATE
ON public.kullanici
TO paylasim_fonksiyon_sahibi;

GRANT SELECT
ON public.sorgu
TO paylasim_fonksiyon_sahibi;

GRANT SELECT, INSERT
ON public.paylasim
TO paylasim_fonksiyon_sahibi;

GRANT INSERT
ON public.denetim_kaydi
TO paylasim_fonksiyon_sahibi;

GRANT USAGE ON SEQUENCE
    public.kullanici_kullanici_id_seq,
    public.paylasim_paylasim_id_seq,
    public.denetim_kaydi_kayit_id_seq
TO paylasim_fonksiyon_sahibi;

DROP POLICY IF EXISTS pf_sorgu_okuma
ON public.sorgu;

CREATE POLICY pf_sorgu_okuma
ON public.sorgu
FOR SELECT
TO paylasim_fonksiyon_sahibi
USING (
    hekim_id = NULLIF(
        current_setting('app.kullanici_id', TRUE), ''
    )::INTEGER
);

DROP POLICY IF EXISTS pf_paylasim_okuma
ON public.paylasim;

CREATE POLICY pf_paylasim_okuma
ON public.paylasim
FOR SELECT
TO paylasim_fonksiyon_sahibi
USING (
    hekim_id = NULLIF(
        current_setting('app.kullanici_id', TRUE), ''
    )::INTEGER
);

DROP POLICY IF EXISTS pf_paylasim_ekleme
ON public.paylasim;

CREATE POLICY pf_paylasim_ekleme
ON public.paylasim
FOR INSERT
TO paylasim_fonksiyon_sahibi
WITH CHECK (
    hekim_id = NULLIF(
        current_setting('app.kullanici_id', TRUE), ''
    )::INTEGER
);

COMMIT;

BEGIN;


ALTER VIEW public.v_bolge_teshis_dagilimi
SET (security_invoker = true);

ALTER VIEW public.v_yas_grubu_kotu_huylu
SET (security_invoker = true);

ALTER VIEW public.v_bolge_ilk_uc_teshis
SET (security_invoker = true);

ALTER VIEW public.v_cok_boyutlu_ozet
SET (security_invoker = true);

ALTER VIEW public.v_hasta_vaka_sayilari
SET (security_invoker = true);

ALTER VIEW public.v_geri_bildirim_istatistikleri
SET (security_invoker = true);

ALTER VIEW public.v_sorgu_teshis_dagilimi
SET (security_invoker = true);


CREATE OR REPLACE VIEW public.v_gunluk_sorgu_istatistikleri
WITH (
    security_invoker = true,
    security_barrier = true
) AS
SELECT
    zaman::DATE AS gun,
    COUNT(*) AS sorgu_sayisi,
    ROUND(AVG(yanit_suresi_ms), 2) AS ortalama_ms,
    ROUND(
        (
            PERCENTILE_CONT(0.95)
            WITHIN GROUP (ORDER BY yanit_suresi_ms)
        )::NUMERIC,
        2
    ) AS p95_ms
FROM public.sorgu
WHERE current_setting('app.rol', true) = 'yonetici'
GROUP BY zaman::DATE;


CREATE OR REPLACE VIEW public.v_denetim_raporu
WITH (
    security_invoker = false,
    security_barrier = true
) AS
SELECT
    d.kayit_id,
    d.kullanici_id,
    d.islem_turu,
    d.tablo_adi,
    d.ilgili_kayit_id,
    d.zaman,
    ROW_NUMBER() OVER (
        PARTITION BY d.kullanici_id, d.islem_turu
        ORDER BY d.zaman DESC, d.kayit_id DESC
    ) AS sira
FROM public.denetim_kaydi d
WHERE current_setting('app.rol', true) = 'yonetici';


CREATE OR REPLACE VIEW public.v_teshis_ozeti
WITH (
    security_invoker = false,
    security_barrier = true
) AS
SELECT
    teshis_id,
    teshis,
    lezyon_sayisi
FROM public.mv_teshis_ozeti
WHERE current_setting('app.rol', true)
    IN ('hekim', 'yonetici');


REVOKE ALL ON public.mv_teshis_ozeti
FROM PUBLIC, uygulama;

REVOKE ALL ON
    public.v_bolge_teshis_dagilimi,
    public.v_yas_grubu_kotu_huylu,
    public.v_bolge_ilk_uc_teshis,
    public.v_cok_boyutlu_ozet,
    public.v_hasta_vaka_sayilari,
    public.v_gunluk_sorgu_istatistikleri,
    public.v_geri_bildirim_istatistikleri,
    public.v_sorgu_teshis_dagilimi,
    public.v_denetim_raporu,
    public.v_teshis_ozeti
FROM PUBLIC;

GRANT SELECT ON
    public.v_bolge_teshis_dagilimi,
    public.v_yas_grubu_kotu_huylu,
    public.v_bolge_ilk_uc_teshis,
    public.v_cok_boyutlu_ozet,
    public.v_hasta_vaka_sayilari,
    public.v_gunluk_sorgu_istatistikleri,
    public.v_geri_bildirim_istatistikleri,
    public.v_sorgu_teshis_dagilimi,
    public.v_denetim_raporu,
    public.v_teshis_ozeti
TO uygulama;

GRANT EXECUTE ON FUNCTION
    public.sorgu_sonuclari_json(BIGINT),
    public.rapor_bolge_teshis_json()
TO uygulama;

COMMIT;

BEGIN;


REVOKE ALL ON
    public.v_filtre_kullanim_istatistikleri
FROM PUBLIC;

GRANT SELECT ON
    public.v_filtre_kullanim_istatistikleri
TO uygulama;

COMMIT;

-- DBR-85 RLS performans iyilestirmesi
BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER POLICY klinik_okuma ON public.anatomik_bolge
USING ((SELECT current_setting('app.rol', true) IN ('hekim', 'yonetici')));

ALTER POLICY klinik_okuma ON public.goruntu
USING ((SELECT current_setting('app.rol', true) IN ('hekim', 'yonetici')));

ALTER POLICY klinik_okuma ON public.goruntu_vektoru
USING ((SELECT current_setting('app.rol', true) IN ('hekim', 'yonetici')));

ALTER POLICY klinik_okuma ON public.kaynak_hasta
USING ((SELECT current_setting('app.rol', true) IN ('hekim', 'yonetici')));

ALTER POLICY klinik_okuma ON public.lezyon
USING ((SELECT current_setting('app.rol', true) IN ('hekim', 'yonetici')));

ALTER POLICY klinik_okuma ON public.model
USING ((SELECT current_setting('app.rol', true) IN ('hekim', 'yonetici')));

ALTER POLICY klinik_okuma ON public.teshis
USING ((SELECT current_setting('app.rol', true) IN ('hekim', 'yonetici')));

COMMIT;
