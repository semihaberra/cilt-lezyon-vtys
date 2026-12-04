BEGIN;

ALTER TABLE kullanici
    ALTER COLUMN sifre_ozeti DROP NOT NULL;

ALTER TABLE kullanici
    ADD COLUMN IF NOT EXISTS davet_token_ozeti TEXT;

ALTER TABLE kullanici
    ADD COLUMN IF NOT EXISTS davet_son_tarih TIMESTAMPTZ;

COMMIT;