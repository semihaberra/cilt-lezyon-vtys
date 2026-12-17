-- 018_eposta_gonderim_kosullari.sql
-- FR-62, FR-63, NFR-19, NFR-31 (PR #21 incelemesi)
--
-- Kuyruktaki bir e-posta, gönderilmeden hemen önce yeniden denetlenir:
--   * alıcı hasta hesabı pasifleştirildiyse ya da
--   * e-postanın bağlı olduğu paylaşım hekim tarafından geri alındıysa
-- e-posta gönderilmez, kayıt "iptal" durumuyla kapanır. "hata" kullanılmaz:
-- gönderilemeyen ile gönderilmesine gerek kalmayan e-posta ayrı tutulur;
-- deneme sayısı (0–3, NFR-31) değişmez.
--
-- Göndericinin denetimi göndermeden hemen önce yaptığı fonksiyon:
--   eposta_gonderim_denetle(eposta_id) -> TRUE: gönder / FALSE: iptal edildi
-- Gönderici yine hiçbir tabloya doğrudan erişemez.
--
-- Bilerek bırakılan küçük pencere: denetim ile SMTP gönderimi arasında
-- (birkaç saniye) paylaşım geri alınırsa e-posta yine gidebilir. Bunu
-- kapatmak için paylaşım satırının FOR SHARE ile kilitlenmesi gerekirdi;
-- PostgreSQL bu kilit için o tabloda UPDATE yetkisi ister ve göndericiye
-- paylaşım tablosunda güncelleme yetkisi vermek en az yetki ilkesine
-- (NFR-19) aykırıdır. E-posta içerik taşımaz (NFR-28) ve hasta geri alınmış
-- paylaşımı göremez (008, aktif_mi = TRUE koşulu).
--
-- Not: ck_eposta_durum kısıtı 009'da tanımlıdır ve burada yeniden
-- tanımlanır. 009 tek başına yeniden çalıştırılırsa "iptal" değeri düşer;
-- 009'dan sonra 018 de yeniden çalıştırılmalıdır.
--
-- Önce 001–012 uygulanmış olmalıdır (009 ve 012'ye bağlıdır).
-- Sorumlu: Berra

BEGIN;

SET LOCAL lock_timeout = '5s';

-- ---------------------------------------------------------------------
-- 1) Yeni durum: iptal
-- ---------------------------------------------------------------------
ALTER TABLE public.eposta_kuyrugu DROP CONSTRAINT IF EXISTS ck_eposta_durum;
ALTER TABLE public.eposta_kuyrugu
ADD CONSTRAINT ck_eposta_durum
CHECK (durum IN ('bekliyor', U&'g\00F6nderildi', 'hata', 'iptal'));

-- ---------------------------------------------------------------------
-- 2) Gönderim fonksiyonlarının sahibine yalnızca gereken sütunlar
-- ---------------------------------------------------------------------
GRANT SELECT (paylasim_id)
ON public.eposta_kuyrugu
TO eposta_gonderim_sahibi;

GRANT SELECT (rol, aktif_mi)
ON public.kullanici
TO eposta_gonderim_sahibi;

-- Paylaşımın içeriği (not, öneri, hekim) değil, yalnızca etkin olup olmadığı
GRANT SELECT (paylasim_id, aktif_mi)
ON public.paylasim
TO eposta_gonderim_sahibi;

-- ---------------------------------------------------------------------
-- 3) Paylaşım tablosunda RLS açık (006): politika olmasaydı fonksiyon
--    hiçbir paylaşımı göremez ve her e-postayı iptal ederdi.
--    Yalnızca kuyrukta bekleyen e-postası olan paylaşımlar görünür.
--    015'teki kısıtlayıcı KVKK politikası bu role uygulanmaz; davetli
--    hastanın (henüz KVKK onayı yok) davetinin gitmesi bu yüzden doğrudur.
-- ---------------------------------------------------------------------
DROP POLICY IF EXISTS eg_paylasim_durum ON public.paylasim;

CREATE POLICY eg_paylasim_durum
ON public.paylasim
FOR SELECT
TO eposta_gonderim_sahibi
USING (
    EXISTS (
        SELECT 1
        FROM public.eposta_kuyrugu AS q
        WHERE q.paylasim_id = paylasim.paylasim_id
          AND q.durum = 'bekliyor'
    )
);

-- ---------------------------------------------------------------------
-- 4) eposta_gonderim_denetle
-- ---------------------------------------------------------------------
-- Gönderici bunu her kayıtta, gönderimle aynı işlemde ilk iş olarak çağırır.
-- Kuyruk satırı FOR UPDATE ile kilitlenir (012'deki fonksiyonlarla aynı).
-- Paylaşım RLS yüzünden görünmezse de e-posta gönderilmez: belirsizlikte
-- güvenli yön "gönderme"dir.
CREATE OR REPLACE FUNCTION public.eposta_gonderim_denetle(
    p_eposta_id INTEGER
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_alici INTEGER;
    v_paylasim BIGINT;
    v_hasta_uygun BOOLEAN;
    v_paylasim_uygun BOOLEAN;
BEGIN
    IF p_eposta_id IS NULL THEN
        RAISE EXCEPTION 'E-posta kimligi zorunlu.'
            USING ERRCODE = '22023';
    END IF;

    SELECT q.alici_kullanici_id, q.paylasim_id
    INTO v_alici, v_paylasim
    FROM public.eposta_kuyrugu AS q
    WHERE q.eposta_id = p_eposta_id
      AND q.durum = 'bekliyor'
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Bekleyen e-posta kaydi bulunamadi.'
            USING ERRCODE = 'P0002';
    END IF;

    SELECT (k.aktif_mi AND k.rol = 'hasta')
    INTO v_hasta_uygun
    FROM public.kullanici AS k
    WHERE k.kullanici_id = v_alici;

    v_hasta_uygun := COALESCE(v_hasta_uygun, FALSE);

    IF v_paylasim IS NULL THEN
        v_paylasim_uygun := TRUE;
    ELSE
        SELECT p.aktif_mi
        INTO v_paylasim_uygun
        FROM public.paylasim AS p
        WHERE p.paylasim_id = v_paylasim;

        v_paylasim_uygun := COALESCE(v_paylasim_uygun, FALSE);
    END IF;

    IF v_hasta_uygun AND v_paylasim_uygun THEN
        RETURN TRUE;
    END IF;

    UPDATE public.eposta_kuyrugu AS q
    SET durum = 'iptal'
    WHERE q.eposta_id = p_eposta_id;

    RETURN FALSE;
END
$$;

-- ---------------------------------------------------------------------
-- 5) Sahiplik ve çağırma yetkisi
-- ---------------------------------------------------------------------
ALTER FUNCTION public.eposta_gonderim_denetle(INTEGER)
OWNER TO eposta_gonderim_sahibi;

REVOKE ALL ON FUNCTION public.eposta_gonderim_denetle(INTEGER) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION public.eposta_gonderim_denetle(INTEGER)
TO eposta_gonderici;

COMMIT;