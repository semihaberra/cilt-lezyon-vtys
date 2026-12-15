CREATE INDEX IF NOT EXISTS idx_goruntu_yas
ON goruntu (yaklasik_yas);

CREATE INDEX IF NOT EXISTS idx_kaynak_hasta_cinsiyet
ON kaynak_hasta (cinsiyet);

CREATE INDEX IF NOT EXISTS idx_lezyon_bolge
ON lezyon (bolge_id);

CREATE INDEX IF NOT EXISTS idx_lezyon_teshis
ON lezyon (teshis_id);

CREATE INDEX IF NOT EXISTS idx_lezyon_bolge_teshis
ON lezyon (bolge_id, teshis_id);

CREATE UNIQUE INDEX IF NOT EXISTS uq_aktif_paylasim
ON paylasim (sorgu_id, hasta_id)
WHERE aktif_mi = TRUE;
CREATE INDEX IF NOT EXISTS idx_goruntu_cinsiyet
ON goruntu (cinsiyet_kod);

BEGIN;

CREATE INDEX IF NOT EXISTS idx_sorgu_hekim_zaman
ON public.sorgu (
    hekim_id,
    zaman DESC,
    sorgu_id DESC
);

CREATE INDEX IF NOT EXISTS idx_paylasim_hasta_zaman_aktif
ON public.paylasim (
    hasta_id,
    paylasim_zamani DESC,
    paylasim_id DESC
)
WHERE aktif_mi = TRUE;

COMMIT;
