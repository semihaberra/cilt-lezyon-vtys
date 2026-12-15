-- 012_davet_ve_eposta_gonderici.sql
-- FR-58, FR-63, NFR-28, NFR-30, NFR-31
--
-- A) davet_kabul: Davetle açılmış hasta hesabının şifresini belirler ve
--    KVKK onayını aynı işlemde kaydeder. Şifre belirleme sayfası
--    tarafından, giriş yapılmadan çağrılır. KVKK onayı denetim kaydına
--    015'teki kvkk_onayla() ile aynı biçimde ('kvkk_onayi') yazılır;
--    böylece tüm onaylar tek sorguyla listelenebilir.
-- B) E-posta göndericisi için üç dar fonksiyon ve ayrı bir giriş rolü.
--    Göndericinin hiçbir tabloya doğrudan erişimi yoktur.
--
-- Hata kaydı bu dosyada değil, Python tarafında hata_yonetimi.hata_kaydet()
-- ile ayrı bağlantıdan yazılır: aynı işlemde yazılsaydı işlem geri
-- alındığında hata kaydı da silinirdi.
--
-- Önce 001–009 uygulanmış olmalıdır. 010–011 ve 013–016'ya bağımlı değildir.
-- eposta_gonderici rolünün şifresi bu dosyada YOKTUR; kurulumdan sonra
-- yönetici elle verir (ALTER ROLE eposta_gonderici PASSWORD '...').
-- Sorumlu: Berra

BEGIN;

-- ---------------------------------------------------------------------
-- 0) Davet anahtarı özetleri benzersiz; davet_kabul aramayı bu indeksle yapar
-- ---------------------------------------------------------------------
CREATE UNIQUE INDEX IF NOT EXISTS uq_kullanici_davet_token_ozeti
ON public.kullanici (davet_token_ozeti)
WHERE davet_token_ozeti IS NOT NULL;

-- ---------------------------------------------------------------------
-- 1) Roller
--    Her fonksiyon grubunun ayrı sahibi var (007, 008 ve 015 ile aynı desen):
--    davet_kabul dışarıdan, giriş yapılmadan çağrıldığı için en açıkta
--    olan fonksiyon; yetkileri göndericinin yetkileriyle karışmasın.
-- ---------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'davet_fonksiyon_sahibi') THEN
        CREATE ROLE davet_fonksiyon_sahibi
            NOLOGIN NOINHERIT NOSUPERUSER
            NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'eposta_gonderim_sahibi') THEN
        CREATE ROLE eposta_gonderim_sahibi
            NOLOGIN NOINHERIT NOSUPERUSER
            NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;

    -- Göndericinin bağlandığı rol. Şifre burada verilmez.
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'eposta_gonderici') THEN
        CREATE ROLE eposta_gonderici
            LOGIN NOINHERIT NOSUPERUSER
            NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public
TO davet_fonksiyon_sahibi, eposta_gonderim_sahibi, eposta_gonderici;

-- Veritabanı adı sabit yazılmaz (011 ve 015 ile aynı yöntem)
DO $$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO eposta_gonderici',
        current_database()
    );
END
$$;

-- ---------------------------------------------------------------------
-- 2) Sahip rollerinin yetkileri (yalnızca gereken sütunlar)
-- ---------------------------------------------------------------------

-- davet_kabul: koşulda kullanılan sütunları okur, dört sütunu günceller
GRANT SELECT (
    kullanici_id,
    rol,
    aktif_mi,
    sifre_ozeti,
    davet_token_ozeti,
    davet_son_tarih
)
ON public.kullanici
TO davet_fonksiyon_sahibi;

GRANT UPDATE (
    sifre_ozeti,
    kvkk_onay_zamani,
    davet_token_ozeti,
    davet_son_tarih
)
ON public.kullanici
TO davet_fonksiyon_sahibi;

GRANT INSERT (
    islem_turu,
    tablo_adi,
    ilgili_kayit_id,
    yeni_deger,
    zaman,
    kullanici_id
)
ON public.denetim_kaydi
TO davet_fonksiyon_sahibi;

GRANT USAGE ON SEQUENCE public.denetim_kaydi_kayit_id_seq
TO davet_fonksiyon_sahibi;

-- Gönderici fonksiyonları: kuyruk ve alıcı bilgisi.
-- sifre_ozeti yalnızca fonksiyon içinde "şifre var mı" sorusu için okunur;
-- gönderici bu değeri hiçbir zaman görmez.
GRANT SELECT (
    eposta_id,
    tur,
    durum,
    deneme_sayisi,
    zaman,
    alici_kullanici_id
)
ON public.eposta_kuyrugu
TO eposta_gonderim_sahibi;

GRANT UPDATE (tur, durum, deneme_sayisi)
ON public.eposta_kuyrugu
TO eposta_gonderim_sahibi;

GRANT SELECT (
    kullanici_id,
    ad_soyad,
    eposta,
    sifre_ozeti,
    davet_son_tarih
)
ON public.kullanici
TO eposta_gonderim_sahibi;

GRANT UPDATE (davet_token_ozeti, davet_son_tarih)
ON public.kullanici
TO eposta_gonderim_sahibi;

-- ---------------------------------------------------------------------
-- 3) davet_kabul
-- ---------------------------------------------------------------------
-- Kontrol ve güncelleme TEK bir UPDATE ile yapılır: aynı bağlantıya iki
-- kez tıklanırsa ilk istek anahtarı siler, ikincisi satır bulamaz.
-- "Önce kontrol et, sonra yaz" iki adım olsaydı ikisi birden geçebilirdi.
-- Şifre, KVKK onay zamanı ve iki denetim kaydı aynı işlemdedir:
-- ya hepsi yazılır ya hiçbiri.
CREATE OR REPLACE FUNCTION public.davet_kabul(
    p_token TEXT,
    p_sifre_ozeti TEXT,
    p_kvkk_onay BOOLEAN
)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_kullanici_id INTEGER;
BEGIN
    -- KVKK onayı (NFR-30) veritabanında da zorunlu: başka bir ekran ya da
    -- hatalı bir çağrı onay kutusunu atlayamaz.
    IF p_kvkk_onay IS NOT TRUE THEN
        RAISE EXCEPTION 'KVKK aydinlatma metni onaylanmadan hesap etkinlestirilemez.'
            USING ERRCODE = '22023';
    END IF;

    -- 007'deki kullanici_olustur ve 015'teki sifre_degistir ile aynı bcrypt denetimi
    IF p_sifre_ozeti IS NULL
       OR p_sifre_ozeti !~
          '^[$]2[aby][$](0[4-9]|[12][0-9]|3[01])[$][./A-Za-z0-9]{53}$'
    THEN
        RAISE EXCEPTION 'Gecersiz bcrypt sifre ozeti.'
            USING ERRCODE = '22023';
    END IF;

    -- secrets.token_urlsafe biçimine uymayan anahtar: ayrıntı vermeden NULL
    IF p_token IS NULL OR p_token !~ '^[A-Za-z0-9_-]{20,100}$' THEN
        RETURN NULL;
    END IF;

    UPDATE public.kullanici AS k
    SET sifre_ozeti       = p_sifre_ozeti,
        kvkk_onay_zamani  = CURRENT_TIMESTAMP,
        davet_token_ozeti = NULL,
        davet_son_tarih   = NULL
    WHERE k.davet_token_ozeti = encode(sha256(convert_to(p_token, 'UTF8')), 'hex')
      AND k.davet_son_tarih > CURRENT_TIMESTAMP
      AND k.sifre_ozeti IS NULL
      AND k.rol = 'hasta'
      AND k.aktif_mi = TRUE
    RETURNING k.kullanici_id INTO v_kullanici_id;

    IF v_kullanici_id IS NULL THEN
        RETURN NULL;
    END IF;

    -- İki denetim kaydı:
    --   davet_kabul: hesabın davetle etkinleştiği
    --   kvkk_onayi : 015'teki kvkk_onayla() ile birebir aynı biçim; KVKK'da
    --                açık rızanın ne zaman verildiği ispatlanabilmeli ve
    --                tüm onaylar tek bir islem_turu ile listelenebilmeli
    INSERT INTO public.denetim_kaydi (
        islem_turu,
        tablo_adi,
        ilgili_kayit_id,
        yeni_deger,
        zaman,
        kullanici_id
    )
    VALUES
        (
            'davet_kabul',
            'kullanici',
            v_kullanici_id::TEXT,
            jsonb_build_object('sifre_belirlendi', TRUE),
            CURRENT_TIMESTAMP,
            v_kullanici_id
        ),
        (
            'kvkk_onayi',
            'kullanici',
            v_kullanici_id::TEXT,
            jsonb_build_object('onaylandi', TRUE),
            CURRENT_TIMESTAMP,
            v_kullanici_id
        );

    RETURN v_kullanici_id;
END
$$;

-- ---------------------------------------------------------------------
-- 4) eposta_bekleyenleri_al
-- ---------------------------------------------------------------------
-- Bekleyen kayıtları en eskiden başlayarak kilitler ve alıcı bilgisiyle
-- döndürür. Tür, gönderim anındaki hesap durumuna göre yeniden belirlenir:
-- davet kuyrukta beklerken hasta şifresini belirlediyse, bağlantısız bir
-- bildirim gönderilir. Kuyruktaki tür de buna göre güncellenir.
CREATE OR REPLACE FUNCTION public.eposta_bekleyenleri_al(
    p_sinir INTEGER DEFAULT 10
)
RETURNS TABLE (
    eposta_id INTEGER,
    tur TEXT,
    deneme_sayisi INTEGER,
    alici_kullanici_id INTEGER,
    alici_ad_soyad TEXT,
    alici_eposta TEXT
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
#variable_conflict use_column
BEGIN
    IF p_sinir IS NULL OR p_sinir NOT BETWEEN 1 AND 100 THEN
        RAISE EXCEPTION 'Gecersiz sinir: 1 ile 100 arasinda olmali.'
            USING ERRCODE = '22023';
    END IF;

    RETURN QUERY
    WITH secilen AS (
        SELECT q.eposta_id
        FROM public.eposta_kuyrugu AS q
        WHERE q.durum = 'bekliyor'
        ORDER BY q.zaman, q.eposta_id
        LIMIT p_sinir
        FOR UPDATE SKIP LOCKED
    ),
    guncellenen AS (
        UPDATE public.eposta_kuyrugu AS q
        SET tur = CASE WHEN k.sifre_ozeti IS NULL THEN 'davet' ELSE 'bildirim' END
        FROM secilen AS s, public.kullanici AS k
        WHERE q.eposta_id = s.eposta_id
          AND k.kullanici_id = q.alici_kullanici_id
        RETURNING q.eposta_id, q.tur, q.deneme_sayisi, q.alici_kullanici_id,
                  q.zaman, k.ad_soyad, k.eposta
    )
    SELECT g.eposta_id,
           g.tur::TEXT,
           g.deneme_sayisi,
           g.alici_kullanici_id,
           g.ad_soyad::TEXT,
           g.eposta::TEXT
    FROM guncellenen AS g
    ORDER BY g.zaman, g.eposta_id;
END
$$;

-- ---------------------------------------------------------------------
-- 5) davet_anahtari_kaydet
-- ---------------------------------------------------------------------
-- Anahtarın kendisi değil, Python'da hesaplanmış SHA-256 özeti gelir:
-- ham anahtar veritabanı bağlantısından hiç geçmez.
-- Aynı hastaya yeni bir davet gönderilirse özet üzerine yazılır; yalnızca
-- son e-postadaki bağlantı geçerli olur.
CREATE OR REPLACE FUNCTION public.davet_anahtari_kaydet(
    p_eposta_id INTEGER,
    p_token_ozeti TEXT
)
RETURNS TIMESTAMPTZ
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_alici INTEGER;
    v_son_tarih TIMESTAMPTZ;
BEGIN
    IF p_token_ozeti IS NULL OR p_token_ozeti !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'Gecersiz davet anahtari ozeti.'
            USING ERRCODE = '22023';
    END IF;

    SELECT q.alici_kullanici_id
    INTO v_alici
    FROM public.eposta_kuyrugu AS q
    JOIN public.kullanici AS k ON k.kullanici_id = q.alici_kullanici_id
    WHERE q.eposta_id = p_eposta_id
      AND q.durum = 'bekliyor'
      AND q.tur = 'davet'
      AND k.sifre_ozeti IS NULL
    FOR UPDATE OF q, k;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Bu kayit icin davet anahtari yazilamaz: bekleyen bir davet degil ya da hasta sifresini belirlemis.'
            USING ERRCODE = '22023';
    END IF;

    UPDATE public.kullanici AS k
    SET davet_token_ozeti = p_token_ozeti,
        davet_son_tarih   = CURRENT_TIMESTAMP + INTERVAL '72 hours'
    WHERE k.kullanici_id = v_alici
      AND k.sifre_ozeti IS NULL
    RETURNING k.davet_son_tarih INTO v_son_tarih;

    RETURN v_son_tarih;
END
$$;

-- ---------------------------------------------------------------------
-- 6) eposta_sonucu_kaydet
-- ---------------------------------------------------------------------
-- deneme_sayisi başarısız denemeleri sayar (CHECK: 0–3). Üçüncü başarısız
-- denemede durum "hata" olur; hata kaydını Python tarafı ayrı bağlantıyla
-- yazar.
CREATE OR REPLACE FUNCTION public.eposta_sonucu_kaydet(
    p_eposta_id INTEGER,
    p_basarili BOOLEAN
)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_deneme INTEGER;
    v_durum TEXT;
BEGIN
    IF p_eposta_id IS NULL OR p_basarili IS NULL THEN
        RAISE EXCEPTION 'E-posta kimligi ve sonuc zorunlu.'
            USING ERRCODE = '22023';
    END IF;

    SELECT q.deneme_sayisi
    INTO v_deneme
    FROM public.eposta_kuyrugu AS q
    WHERE q.eposta_id = p_eposta_id
      AND q.durum = 'bekliyor'
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Bekleyen e-posta kaydi bulunamadi.'
            USING ERRCODE = 'P0002';
    END IF;

    IF p_basarili THEN
        v_durum := U&'g\00F6nderildi';
    ELSIF v_deneme + 1 >= 3 THEN
        v_durum := 'hata';
    ELSE
        v_durum := 'bekliyor';
    END IF;

    UPDATE public.eposta_kuyrugu AS q
    SET durum = v_durum,
        deneme_sayisi = CASE
                            WHEN p_basarili THEN q.deneme_sayisi
                            ELSE q.deneme_sayisi + 1
                        END
    WHERE q.eposta_id = p_eposta_id;

    RETURN v_durum;
END
$$;

-- ---------------------------------------------------------------------
-- 7) Sahiplik ve çağırma yetkileri
-- ---------------------------------------------------------------------
ALTER FUNCTION public.davet_kabul(TEXT, TEXT, BOOLEAN)
OWNER TO davet_fonksiyon_sahibi;

ALTER FUNCTION public.eposta_bekleyenleri_al(INTEGER)
OWNER TO eposta_gonderim_sahibi;

ALTER FUNCTION public.davet_anahtari_kaydet(INTEGER, TEXT)
OWNER TO eposta_gonderim_sahibi;

ALTER FUNCTION public.eposta_sonucu_kaydet(INTEGER, BOOLEAN)
OWNER TO eposta_gonderim_sahibi;

REVOKE ALL ON FUNCTION public.davet_kabul(TEXT, TEXT, BOOLEAN) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.eposta_bekleyenleri_al(INTEGER) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.davet_anahtari_kaydet(INTEGER, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.eposta_sonucu_kaydet(INTEGER, BOOLEAN) FROM PUBLIC;

-- Şifre belirleme sayfası uygulama rolüyle bağlanır
GRANT EXECUTE ON FUNCTION public.davet_kabul(TEXT, TEXT, BOOLEAN)
TO uygulama;

-- Göndericinin yapabildiği her şey bu üç fonksiyondan ibaret
GRANT EXECUTE ON FUNCTION
    public.eposta_bekleyenleri_al(INTEGER),
    public.davet_anahtari_kaydet(INTEGER, TEXT),
    public.eposta_sonucu_kaydet(INTEGER, BOOLEAN)
TO eposta_gonderici;

COMMIT;