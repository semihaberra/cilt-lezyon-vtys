BEGIN;

ALTER TABLE goruntu
ADD CONSTRAINT ck_goruntu_yas
CHECK (yaklasik_yas BETWEEN 0 AND 120);

ALTER TABLE kaynak_hasta
ADD CONSTRAINT ck_kaynak_hasta_cinsiyet
CHECK (cinsiyet IN ('male', 'female'));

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
        sorgu_kaynagi = U&'y\00FCklenen'
        AND kaynak_goruntu_id IS NULL
    )
);

ALTER TABLE model
ADD CONSTRAINT ck_model_vektor_boyutu
CHECK (vektor_boyutu = 512);

ALTER TABLE sorgu_sonucu
ADD CONSTRAINT uq_sorgu_sira
UNIQUE (sorgu_id, sira);

ALTER TABLE goruntu
ADD CONSTRAINT ck_goruntu_veri_seti
CHECK (veri_seti IN ('isic2020', 'ham10000'));

ALTER TABLE goruntu
ADD CONSTRAINT ck_goruntu_cinsiyet_kod
CHECK (
    cinsiyet_kod IS NULL
    OR cinsiyet_kod IN ('male', 'female')
);

COMMIT;