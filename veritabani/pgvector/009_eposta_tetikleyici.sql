-- 009_eposta_tetikleyici.sql
-- FR-58, FR-63, NFR-31: Paylaşım eklendiğinde, aynı veritabanı işlemi içinde
-- e-posta kuyruğuna "bekliyor" durumunda bir kayıt ekleyen tetikleyici.
-- Önce 002, 003, 006 ve 007 uygulanmış olmalıdır.
-- Sorumlu: Berra

BEGIN;

-- 1) Kuyruk tablosu için kısıtlar
--    (tur ve durum yalnızca belirlenen değerleri alabilir)
ALTER TABLE eposta_kuyrugu DROP CONSTRAINT IF EXISTS ck_eposta_tur;
ALTER TABLE eposta_kuyrugu
ADD CONSTRAINT ck_eposta_tur
CHECK (tur IN ('davet', 'bildirim'));

ALTER TABLE eposta_kuyrugu DROP CONSTRAINT IF EXISTS ck_eposta_durum;
ALTER TABLE eposta_kuyrugu
ADD CONSTRAINT ck_eposta_durum
CHECK (durum IN ('bekliyor', U&'g\00F6nderildi', 'hata'));

ALTER TABLE eposta_kuyrugu DROP CONSTRAINT IF EXISTS ck_eposta_deneme;
ALTER TABLE eposta_kuyrugu
ADD CONSTRAINT ck_eposta_deneme
CHECK (deneme_sayisi BETWEEN 0 AND 3);

-- 2) Kısmi indeks: gönderici yalnızca bekleyen satırları okur
CREATE INDEX IF NOT EXISTS ix_eposta_kuyrugu_bekleyen
ON eposta_kuyrugu (zaman)
WHERE durum = 'bekliyor';

-- 3) Tetikleyici fonksiyonu
--    SECURITY DEFINER: uygulama rolünün kuyruk ve kullanıcı tablolarında
--    yetkisi yoktur; fonksiyon sahibinin yetkisiyle çalışır.
CREATE OR REPLACE FUNCTION eposta_kuyruguna_ekle()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_sifre_ozeti TEXT;
BEGIN
    SELECT sifre_ozeti INTO v_sifre_ozeti
    FROM kullanici
    WHERE kullanici_id = NEW.hasta_id;

    INSERT INTO eposta_kuyrugu
        (tur, durum, deneme_sayisi, zaman, alici_kullanici_id, paylasim_id)
    VALUES (
        CASE WHEN v_sifre_ozeti IS NULL THEN 'davet' ELSE 'bildirim' END,
        'bekliyor',
        0,
        CURRENT_TIMESTAMP,
        NEW.hasta_id,
        NEW.paylasim_id
    );

    RETURN NEW;
END;
$$;

-- 4) Tetikleyici
DROP TRIGGER IF EXISTS trg_paylasim_eposta ON paylasim;
CREATE TRIGGER trg_paylasim_eposta
AFTER INSERT ON paylasim
FOR EACH ROW
EXECUTE FUNCTION eposta_kuyruguna_ekle();

COMMIT;