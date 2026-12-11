CREATE OR REPLACE VIEW v_bolge_teshis_dagilimi AS
SELECT
    COALESCE(b.ad, 'bilinmiyor') AS bolge,
    COALESCE(t.ad, 'bilinmiyor') AS teshis,
    COUNT(*) AS lezyon_sayisi
FROM lezyon l
LEFT JOIN anatomik_bolge b ON l.bolge_id = b.bolge_id
LEFT JOIN teshis t ON l.teshis_id = t.teshis_id
WHERE EXISTS (
    SELECT 1
    FROM goruntu g
    WHERE g.lezyon_id = l.lezyon_id
      AND g.kopya_mi = FALSE
)
GROUP BY
    COALESCE(b.ad, 'bilinmiyor'),
    COALESCE(t.ad, 'bilinmiyor');


CREATE OR REPLACE VIEW v_yas_grubu_kotu_huylu AS
WITH yas_verileri AS (
    SELECT
        CASE
            WHEN g.yaklasik_yas IS NULL THEN 'bilinmiyor'
            WHEN g.yaklasik_yas < 20 THEN '0-19'
            WHEN g.yaklasik_yas < 40 THEN '20-39'
            WHEN g.yaklasik_yas < 60 THEN '40-59'
            WHEN g.yaklasik_yas < 80 THEN '60-79'
            ELSE '80+'
        END AS yas_grubu,
        l.kotu_huylu
    FROM goruntu g
    JOIN lezyon l ON g.lezyon_id = l.lezyon_id
    WHERE g.kopya_mi = FALSE  
)
SELECT
    yas_grubu,
    COUNT(*) AS toplam_goruntu,
    COUNT(*) FILTER (WHERE kotu_huylu = TRUE)
        AS kotu_huylu_goruntu,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE kotu_huylu = TRUE)
        / NULLIF(COUNT(*), 0),
        2
    ) AS kotu_huylu_yuzde
FROM yas_verileri
GROUP BY yas_grubu;


CREATE OR REPLACE VIEW v_bolge_ilk_uc_teshis AS
SELECT
    bolge,
    teshis,
    lezyon_sayisi,
    sira
FROM (
    SELECT
        bolge,
        teshis,
        lezyon_sayisi,
        RANK() OVER (
            PARTITION BY bolge
            ORDER BY lezyon_sayisi DESC
        ) AS sira
    FROM v_bolge_teshis_dagilimi
) AS sirali
WHERE sira <= 3;


CREATE OR REPLACE VIEW v_cok_boyutlu_ozet AS
SELECT
    CASE
        WHEN GROUPING(g.cinsiyet_kod) = 1 THEN 'tum cinsiyetler'
        ELSE COALESCE(g.cinsiyet_kod, 'bilinmiyor')
    END AS cinsiyet,

    CASE
        WHEN GROUPING(b.ad) = 1 THEN 'tum bolgeler'
        ELSE COALESCE(b.ad, 'bilinmiyor')
    END AS bolge,

    CASE
        WHEN GROUPING(t.ad) = 1 THEN 'tum teshisler'
        ELSE COALESCE(t.ad, 'bilinmiyor')
    END AS teshis,

    COUNT(DISTINCT l.lezyon_id) AS lezyon_sayisi

FROM goruntu g
JOIN lezyon l ON g.lezyon_id = l.lezyon_id
LEFT JOIN anatomik_bolge b ON l.bolge_id = b.bolge_id
LEFT JOIN teshis t ON l.teshis_id = t.teshis_id

WHERE g.kopya_mi = FALSE

GROUP BY ROLLUP (g.cinsiyet_kod, b.ad, t.ad)
HAVING COUNT(*) > 0;


CREATE OR REPLACE VIEW v_hasta_vaka_sayilari AS
SELECT
    h.hasta_id,
    COUNT(DISTINCT g.lezyon_id) AS lezyon_sayisi,
    COUNT(DISTINCT g.goruntu_id) AS goruntu_sayisi
FROM kaynak_hasta h
LEFT JOIN lezyon l ON h.hasta_id = l.hasta_id
LEFT JOIN goruntu g
    ON l.lezyon_id = g.lezyon_id
    AND g.kopya_mi = FALSE
GROUP BY h.hasta_id;


CREATE OR REPLACE VIEW v_gunluk_sorgu_istatistikleri AS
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
FROM sorgu
GROUP BY zaman::DATE;


CREATE OR REPLACE VIEW v_geri_bildirim_istatistikleri AS
SELECT
    hekim_id,
    COUNT(*) AS toplam_geri_bildirim,
    COUNT(*) FILTER (WHERE faydali_mi = TRUE)
        AS faydali_sayisi,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE faydali_mi = TRUE)
        / NULLIF(COUNT(*), 0),
        2
    ) AS faydalilik_yuzdesi
FROM geri_bildirim
GROUP BY hekim_id;


CREATE OR REPLACE VIEW v_hasta_paylasim_ozeti
WITH (security_invoker = true) AS
SELECT
    p.paylasim_id,
    p.hasta_id,
    p.hekim_id,
    p.hekim_notu,
    p.kontrol_onerisi,
    p.paylasim_zamani
FROM paylasim p
WHERE p.aktif_mi = TRUE
  AND p.hasta_id =
      NULLIF(current_setting('app.kullanici_id', true), '')::INTEGER;


CREATE MATERIALIZED VIEW mv_teshis_ozeti AS
SELECT
    t.teshis_id,
    t.ad AS teshis,
    COUNT(l.lezyon_id) AS lezyon_sayisi
FROM teshis t
LEFT JOIN lezyon l
    ON t.teshis_id = l.teshis_id
    AND EXISTS (
        SELECT 1
        FROM goruntu g
        WHERE g.lezyon_id = l.lezyon_id
          AND g.kopya_mi = FALSE
    )
GROUP BY t.teshis_id, t.ad
WITH DATA;

CREATE UNIQUE INDEX uq_mv_teshis_ozeti
ON mv_teshis_ozeti (teshis_id);
CREATE OR REPLACE VIEW v_sorgu_teshis_dagilimi
WITH (security_invoker = true) AS
WITH dagilim AS (
    SELECT
        ss.sorgu_id,
        COALESCE(t.ad, 'bilinmiyor') AS teshis,
        COUNT(*) AS sonuc_sayisi
    FROM sorgu_sonucu ss
    JOIN sorgu s ON ss.sorgu_id = s.sorgu_id
    JOIN goruntu g ON ss.goruntu_id = g.goruntu_id
    JOIN lezyon l ON g.lezyon_id = l.lezyon_id
    LEFT JOIN teshis t ON l.teshis_id = t.teshis_id
    GROUP BY
        ss.sorgu_id,
        COALESCE(t.ad, 'bilinmiyor')
)
SELECT
    sorgu_id,
    teshis,
    sonuc_sayisi,
    ROUND(
        100.0 * sonuc_sayisi
        / NULLIF(
            SUM(sonuc_sayisi) OVER (
                PARTITION BY sorgu_id
            ),
            0
        ),
        2
    ) AS yuzde
FROM dagilim;


CREATE OR REPLACE FUNCTION sorgu_sonuclari_json(
    p_sorgu_id BIGINT
)
RETURNS JSON
LANGUAGE SQL
STABLE
SECURITY INVOKER
SET search_path = pg_catalog, public, pg_temp
AS $$
    SELECT COALESCE(
        json_agg(row_to_json(x) ORDER BY x.sira),
        '[]'::json
    )
    FROM (
        SELECT
            ss.sira,
            g.goruntu_id,
            l.lezyon_id,
            COALESCE(t.ad, 'bilinmiyor') AS teshis,
            g.yaklasik_yas AS yas,
            COALESCE(g.cinsiyet_kod, 'bilinmiyor') AS cinsiyet,
            COALESCE(b.ad, 'bilinmiyor') AS bolge,
            l.kotu_huylu,
            ss.benzerlik_skoru,
            ss.ilgili_mi
        FROM public.sorgu_sonucu ss
        JOIN public.sorgu s
            ON ss.sorgu_id = s.sorgu_id
        JOIN public.goruntu g
            ON ss.goruntu_id = g.goruntu_id
        JOIN public.lezyon l
            ON g.lezyon_id = l.lezyon_id
        LEFT JOIN public.teshis t
            ON l.teshis_id = t.teshis_id
        LEFT JOIN public.anatomik_bolge b
            ON l.bolge_id = b.bolge_id
        WHERE ss.sorgu_id = p_sorgu_id
    ) x;
$$;

REVOKE ALL ON FUNCTION
sorgu_sonuclari_json(BIGINT) FROM PUBLIC;


CREATE OR REPLACE FUNCTION rapor_bolge_teshis_json()
RETURNS JSON
LANGUAGE SQL
STABLE
SECURITY INVOKER
SET search_path = pg_catalog, public, pg_temp
AS $$
    SELECT COALESCE(
        json_agg(
            row_to_json(x)
            ORDER BY x.bolge, x.teshis
        ),
        '[]'::json
    )
    FROM public.v_bolge_teshis_dagilimi x;
$$;

REVOKE ALL ON FUNCTION
rapor_bolge_teshis_json() FROM PUBLIC;


CREATE OR REPLACE VIEW v_denetim_raporu
WITH (security_invoker = true) AS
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
FROM public.denetim_kaydi d;

REVOKE ALL ON v_denetim_raporu FROM PUBLIC;


CREATE OR REPLACE VIEW public.v_filtre_kullanim_istatistikleri
WITH (
    security_invoker = true,
    security_barrier = true
) AS
SELECT
    f.filtre,
    COUNT(*) AS kullanim_sayisi
FROM public.sorgu s
CROSS JOIN LATERAL (
    VALUES
        (
            'yas',
            jsonb_typeof(s.filtreler -> 'yas_min') = 'number'
            OR
            jsonb_typeof(s.filtreler -> 'yas_max') = 'number'
        ),
        (
            'cinsiyet',
            NULLIF(
                BTRIM(s.filtreler ->> 'cinsiyet'),
                ''
            ) IS NOT NULL
        ),
        (
            'bolge',
            NULLIF(
                BTRIM(s.filtreler ->> 'bolge'),
                ''
            ) IS NOT NULL
        ),
        (
            'teshis',
            jsonb_typeof(s.filtreler -> 'teshisler') = 'array'
            AND
            s.filtreler -> 'teshisler' <> '[]'::jsonb
        ),
        (
            'min_benzerlik',
            jsonb_typeof(
                s.filtreler -> 'min_benzerlik'
            ) = 'number'
        ),
        (
            'yalniz_bilinen',
            s.filtreler -> 'yalniz_bilinen' = 'true'::jsonb
        )
) AS f(filtre, aktif)
WHERE f.aktif IS TRUE
  AND current_setting('app.rol', true) = 'yonetici'
GROUP BY f.filtre;

