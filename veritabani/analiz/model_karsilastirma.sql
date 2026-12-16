-- Model karsilastirma analizi (FR-46, FR-47) - Dilara
--
-- Soru: Benzer vaka aramasinda hangi model, sorgu goruntusuyle ayni teshise
-- sahip vakalari daha cok getiriyor? CLIP mi, BiomedCLIP mi?
--
-- Yontem:
--   * Yalnizca teshisi bilinen, kopya olmayan goruntuler kullanilir
--     (hem sorgu hem aday olarak).
--   * Her teshisten en fazla 50 goruntu sorgu olarak secilir. Secim md5 sirasina
--     gore yapildigi icin her calistirmada ayni ornek cikar (tekrarlanabilir).
--     Az goruntusu olan teshisler de boylece temsil edilir.
--   * Her sorgu goruntusu icin iki modelde ayri ayri en benzer 10 vaka bulunur
--     (kosinus uzakligi, <=>). Ayni lezyonun ve ayni hastanin diger goruntuleri
--     aday sayilmaz: aksi halde sonuc ayni lezyonu bulmayi olcer, modeli degil.
--   * Arama kesin (tam tarama) yapilir: model_id sorguda sabit degil, bu yuzden
--     modele ozel HNSW indeksleri kullanilmaz. Bu bilerek boyle: karsilastirmaya
--     yaklasik arama (ANN) hatasi karismaz, yalnizca modeller olculur.
--   * Sans duzeyi: o teshisin aday havuzundaki payi. Rastgele 10 vaka secilseydi
--     beklenen dogru orani budur; modelin bunun ne kadar ustunde oldugu onemli.
--
-- Cikti: her teshis icin bir satir ve en altta "Genel" satiri (ROLLUP).
--   ilk1  : en benzer 1. vakanin teshisi dogru olan sorgularin orani (%)
--   ilk5  : ilk 5 vakada dogru teshis orani (%)
--   ilk10 : ilk 10 vakada dogru teshis orani (%)  -> FR-46 ana olcut
--
-- Calistirma: veritabani sahibi (postgres) kullanicisiyla. Uygulama rolüyle
-- calistirilacaksa once: SET app.rol = 'yonetici';
-- Sure: tam tarama yapildigi icin birkac dakika surebilir.

WITH aday AS (
    -- Aranabilir ve teshisi bilinen goruntuler
    SELECT g.goruntu_id, g.lezyon_id, l.hasta_id, l.teshis_id
    FROM goruntu g
    JOIN lezyon l ON l.lezyon_id = g.lezyon_id
    WHERE g.kopya_mi = FALSE
      AND l.teshis_id <> 'unknown'
),
sans AS (
    -- Her teshisin aday havuzundaki payi (sans duzeyi)
    SELECT teshis_id,
           COUNT(*)::NUMERIC / SUM(COUNT(*)) OVER () AS pay
    FROM aday
    GROUP BY teshis_id
),
ornek AS (
    -- Her teshisten en fazla 50 sorgu goruntusu (tekrarlanabilir secim)
    SELECT goruntu_id, lezyon_id, hasta_id, teshis_id
    FROM (
        SELECT a.*,
               ROW_NUMBER() OVER (PARTITION BY a.teshis_id
                                  ORDER BY md5(a.goruntu_id)) AS sira
        FROM aday a
    ) x
    WHERE sira <= 50
),
modeller AS (
    SELECT model_id, LOWER(ad) AS model
    FROM model
    WHERE LOWER(ad) IN ('clip', 'biomedclip')
),
komsular AS (
    -- Her sorgu ve her model icin en benzer 10 vaka
    SELECT o.goruntu_id AS sorgu_id,
           o.teshis_id  AS sorgu_teshis,
           m.model,
           k.teshis_id  AS komsu_teshis,
           ROW_NUMBER() OVER (PARTITION BY o.goruntu_id, m.model
                              ORDER BY k.uzaklik) AS sira
    FROM ornek o
    CROSS JOIN modeller m
    JOIN goruntu_vektoru sv
      ON sv.goruntu_id = o.goruntu_id
     AND sv.model_id = m.model_id
    CROSS JOIN LATERAL (
        SELECT a.teshis_id, v.vektor <=> sv.vektor AS uzaklik
        FROM goruntu_vektoru v
        JOIN aday a ON a.goruntu_id = v.goruntu_id
        WHERE v.model_id = m.model_id
          AND a.lezyon_id <> o.lezyon_id
          AND (o.hasta_id IS NULL OR a.hasta_id IS DISTINCT FROM o.hasta_id)
        ORDER BY uzaklik
        LIMIT 10
    ) k
),
sorgu_basari AS (
    -- Sorgu basina: ilk 1 / 5 / 10 vakada dogru teshis orani
    SELECT sorgu_id, sorgu_teshis, model,
           AVG((komsu_teshis = sorgu_teshis)::INT) FILTER (WHERE sira = 1)   AS ilk1,
           AVG((komsu_teshis = sorgu_teshis)::INT) FILTER (WHERE sira <= 5)  AS ilk5,
           AVG((komsu_teshis = sorgu_teshis)::INT)                           AS ilk10
    FROM komsular
    GROUP BY sorgu_id, sorgu_teshis, model
)
SELECT
    CASE WHEN GROUPING(t.ad) = 1 THEN 'Genel (tüm örnek)' ELSE t.ad END       AS teshis,
    COUNT(*) FILTER (WHERE s.model = 'clip')                                  AS sorgu_sayisi,
    ROUND(100 * AVG(sn.pay) FILTER (WHERE s.model = 'clip'), 1)               AS sans_duzeyi,
    ROUND(100 * AVG(s.ilk1)  FILTER (WHERE s.model = 'clip'), 1)              AS clip_ilk1,
    ROUND(100 * AVG(s.ilk1)  FILTER (WHERE s.model = 'biomedclip'), 1)        AS biomedclip_ilk1,
    ROUND(100 * AVG(s.ilk5)  FILTER (WHERE s.model = 'clip'), 1)              AS clip_ilk5,
    ROUND(100 * AVG(s.ilk5)  FILTER (WHERE s.model = 'biomedclip'), 1)        AS biomedclip_ilk5,
    ROUND(100 * AVG(s.ilk10) FILTER (WHERE s.model = 'clip'), 1)              AS clip_ilk10,
    ROUND(100 * AVG(s.ilk10) FILTER (WHERE s.model = 'biomedclip'), 1)        AS biomedclip_ilk10,
    ROUND(100 * (AVG(s.ilk10) FILTER (WHERE s.model = 'biomedclip')
               - AVG(s.ilk10) FILTER (WHERE s.model = 'clip')), 1)            AS fark_ilk10
FROM sorgu_basari s
JOIN teshis t ON t.teshis_id = s.sorgu_teshis
JOIN sans sn  ON sn.teshis_id = s.sorgu_teshis
GROUP BY ROLLUP (t.ad)
ORDER BY GROUPING(t.ad), t.ad;
