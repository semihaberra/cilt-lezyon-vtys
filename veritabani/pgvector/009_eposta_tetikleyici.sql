-- 009_eposta_tetikleyici.sql
-- FR-58, FR-63, NFR-31: Paylaşım eklendiğinde, aynı veritabanı işlemi içinde
-- e-posta kuyruğuna "bekliyor" durumunda bir kayıt ekleyen tetikleyici.
-- Hastanın şifresi yoksa (davetle açılmış hesap) tür "davet", varsa "bildirim" olur.
-- Önce 001–008 uygulanmış olmalıdır.
-- Sorumlu: Berra

BEGIN;

-- 1) Kuyruk tablosu için kısıtlar
--    (tur ve durum yalnızca belirlenen değerleri alabilir)
ALTER TABLE public.eposta_kuyrugu DROP CONSTRAINT IF EXISTS ck_eposta_tur;
ALTER TABLE public.eposta_kuyrugu
ADD CONSTRAINT ck_eposta_tur
CHECK (tur IN ('davet', 'bildirim'));

ALTER TABLE public.eposta_kuyrugu DROP CONSTRAINT IF EXISTS ck_eposta_durum;
ALTER TABLE public.eposta_kuyrugu
ADD CONSTRAINT ck_eposta_durum
CHECK (durum IN ('bekliyor', U&'g\00F6nderildi', 'hata'));

ALTER TABLE public.eposta_kuyrugu DROP CONSTRAINT IF EXISTS ck_eposta_deneme;
ALTER TABLE public.eposta_kuyrugu
ADD CONSTRAINT ck_eposta_deneme
CHECK (deneme_sayisi BETWEEN 0 AND 3);

-- 2) Kısmi indeks: gönderici yalnızca bekleyen satırları okur
CREATE INDEX IF NOT EXISTS ix_eposta_kuyrugu_bekleyen
ON public.eposta_kuyrugu (zaman)
WHERE durum = 'bekliyor';

-- 3) Fonksiyon sahibi rol (en az yetki)
--    Tetikleyici fonksiyonu SECURITY DEFINER olduğu için sahibinin yetkisiyle çalışır.
--    Sahip süper kullanıcı değil; yalnızca bu işin gerektirdiği yetkilere sahip ayrı bir rol
--    (008'deki paylasim_fonksiyon_sahibi ile aynı desen).
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'eposta_fonksiyon_sahibi'
    ) THEN
        CREATE ROLE eposta_fonksiyon_sahibi
            NOLOGIN NOINHERIT NOBYPASSRLS;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public
TO eposta_fonksiyon_sahibi;

-- Yalnızca tür kararı için gereken iki sütun okunabilir
GRANT SELECT (kullanici_id, sifre_ozeti) ON public.kullanici
TO eposta_fonksiyon_sahibi;

GRANT INSERT ON public.eposta_kuyrugu
TO eposta_fonksiyon_sahibi;

-- Kimlik sütununun sıra üreteci varsa kullanım yetkisi
DO $$
DECLARE
    v_sira TEXT;
BEGIN
    v_sira := pg_get_serial_sequence('public.eposta_kuyrugu', 'eposta_id');
    IF v_sira IS NOT NULL THEN
        EXECUTE format('GRANT USAGE ON SEQUENCE %s TO eposta_fonksiyon_sahibi', v_sira);
    END IF;
END
$$;

-- 4) Tetikleyici fonksiyonu
--    search_path sabit ve pg_temp en sonda: kullanıcı aynı adlı geçici tablo açarak
--    fonksiyonu kandıramaz. Tablo adları ayrıca public. ile tam yazılır.
CREATE OR REPLACE FUNCTION public.eposta_kuyruguna_ekle()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_sifre_ozeti TEXT;
BEGIN
    SELECT k.sifre_ozeti INTO v_sifre_ozeti
    FROM public.kullanici k
    WHERE k.kullanici_id = NEW.hasta_id;

    INSERT INTO public.eposta_kuyrugu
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

REVOKE ALL ON FUNCTION public.eposta_kuyruguna_ekle() FROM PUBLIC;

ALTER FUNCTION public.eposta_kuyruguna_ekle()
OWNER TO eposta_fonksiyon_sahibi;

-- 5) Tetikleyici
DROP TRIGGER IF EXISTS trg_paylasim_eposta ON public.paylasim;
CREATE TRIGGER trg_paylasim_eposta
AFTER INSERT ON public.paylasim
FOR EACH ROW
EXECUTE FUNCTION public.eposta_kuyruguna_ekle();

COMMIT;