BEGIN;

ALTER TABLE goruntu
ADD CONSTRAINT ck_goruntu_yas
CHECK (yaklasik_yas BETWEEN 0 AND 120);

ALTER TABLE kaynak_hasta
ADD CONSTRAINT ck_kaynak_hasta_cinsiyet
CHECK (cinsiyet IN ('erkek', 'kadın', 'bilinmiyor'));

ALTER TABLE goruntu_vektoru
ADD CONSTRAINT uq_goruntu_model
UNIQUE (goruntu_id, model_id);

ALTER TABLE kullanici
ADD CONSTRAINT uq_kullanici_eposta
UNIQUE (eposta);

ALTER TABLE sorgu_sonucu
ADD CONSTRAINT ck_sorgu_sonucu_benzerlik
CHECK (benzerlik_skoru BETWEEN 0 AND 1);

ALTER TABLE sorgu_sonucu
ADD CONSTRAINT ck_sorgu_sonucu_sira
CHECK (sira >= 1);

ALTER TABLE geri_bildirim
ADD CONSTRAINT uq_geri_bildirim_sorgu
UNIQUE (sorgu_id);

ALTER TABLE kullanici
ADD CONSTRAINT ck_kullanici_rol
CHECK (rol IN ('hekim', 'hasta', 'yonetici'));

ALTER TABLE sorgu
ADD CONSTRAINT ck_sorgu_kaynagi
CHECK(
    (
        sorgu_kaynagi = 'veri seti'
        AND kaynak_goruntu_id IS NOT NULL
    )
    OR
    (
        sorgu_kaynagi = 'yüklenen'
        AND kaynak_goruntu_id IS NULL
    )
);

COMMIT;