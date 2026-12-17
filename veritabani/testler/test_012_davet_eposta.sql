-- test_012_davet_eposta.sql
-- 012_davet_ve_eposta_gonderici.sql testleri.
-- Tek işlem içinde çalışır ve ROLLBACK ile biter; veri bırakmaz.
-- Başarısız test RAISE EXCEPTION ile durur; geçen test NOTICE yazar.
--
-- davet_kabul'ü çağıran rol kuruluma göre seçilir (test.davet_rolu ayarı):
--   015 kuruluysa (uygulama_kimlik_giris rolü varsa): uygulama_kimlik_giris.
--     015, davet_kabul yetkisini uygulama rolünden alıp bu role verir.
--     TEST 13 yetkinin gerçekten taşındığını da sınar.
--   015 kurulu değilse (yalnız 001–009 + 012): 012'nin yetki verdiği uygulama rolü.
--
-- Çalıştırma:
--   docker exec -i vtys-test psql -U postgres -d vtys -v ON_ERROR_STOP=1 < veritabani/testler/test_012_davet_eposta.sql

BEGIN;

-- ---------------------------------------------------------------------
-- davet_kabul'ü çağıracak rolün seçimi (işlem sonuna kadar geçerli)
-- ---------------------------------------------------------------------
SELECT set_config(
    'test.davet_rolu',
    CASE WHEN EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'uygulama_kimlik_giris')
         THEN 'uygulama_kimlik_giris'
         ELSE 'uygulama'
    END,
    true
) AS davet_kabul_rolu;

-- ---------------------------------------------------------------------
-- Hazırlık (postgres olarak)
--   9101: davetli hasta (şifresiz)
--   9102: kayıtlı hasta (şifreli)
--   9103: davetli hasta (süresi dolacak / gönderimi başarısız olacak)
-- Kuyruk kayıtları 2000 yılına tarihlenir: en eski bekleyenler bunlar olur.
-- ---------------------------------------------------------------------
INSERT INTO public.kullanici
    (kullanici_id, ad_soyad, eposta, sifre_ozeti, rol, aktif_mi, olusturma_zamani)
VALUES
    (9101, 'Test Hasta Davetli', 'test.davetli@ornek.invalid', NULL,
     'hasta', TRUE, CURRENT_TIMESTAMP),
    (9102, 'Test Hasta Kayitli', 'test.kayitli@ornek.invalid', '$2b$12$' || repeat('a', 53),
     'hasta', TRUE, CURRENT_TIMESTAMP),
    (9103, 'Test Hasta Suresi', 'test.suresi@ornek.invalid', NULL,
     'hasta', TRUE, CURRENT_TIMESTAMP);

INSERT INTO public.eposta_kuyrugu
    (eposta_id, tur, durum, deneme_sayisi, zaman, alici_kullanici_id, paylasim_id)
VALUES
    (9201, 'davet', 'bekliyor', 0, TIMESTAMPTZ '2000-01-01 00:00:01+00', 9101, NULL),
    (9202, 'davet', 'bekliyor', 0, TIMESTAMPTZ '2000-01-01 00:00:02+00', 9102, NULL),
    (9203, 'davet', 'bekliyor', 0, TIMESTAMPTZ '2000-01-01 00:00:03+00', 9103, NULL);

-- ---------------------------------------------------------------------
-- TEST 1: Gönderici bekleyenleri alır; şifresi olan hastaya giden davet
--         bildirime çevrilir.
-- ---------------------------------------------------------------------
DO $$
DECLARE
    r RECORD;
    v_sayi INTEGER := 0;
    v_tur_9201 TEXT;
    v_tur_9202 TEXT;
BEGIN
    SET LOCAL ROLE eposta_gonderici;
    FOR r IN SELECT * FROM public.eposta_bekleyenleri_al(3) LOOP
        v_sayi := v_sayi + 1;
        IF r.eposta_id = 9201 THEN v_tur_9201 := r.tur; END IF;
        IF r.eposta_id = 9202 THEN v_tur_9202 := r.tur; END IF;
    END LOOP;
    RESET ROLE;

    IF v_sayi <> 3
       OR v_tur_9201 IS DISTINCT FROM 'davet'
       OR v_tur_9202 IS DISTINCT FROM 'bildirim'
    THEN
        RAISE EXCEPTION 'TEST 1 BASARISIZ: sayi=%, 9201=%, 9202=%',
            v_sayi, v_tur_9201, v_tur_9202;
    END IF;

    IF (SELECT tur FROM public.eposta_kuyrugu WHERE eposta_id = 9202) <> 'bildirim' THEN
        RAISE EXCEPTION 'TEST 1 BASARISIZ: kuyruktaki tur guncellenmedi';
    END IF;

    RAISE NOTICE 'TEST 1 gecti: bekleyenler alindi, sifreli hastaya giden davet bildirime cevrildi';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 2: Gönderici davet anahtarının özetini yazar; son tarih 72 saat sonra.
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v_ozet TEXT := encode(sha256(convert_to('TestAnahtari_0123456789abcdefXYZ', 'UTF8')), 'hex');
    v_son TIMESTAMPTZ;
BEGIN
    SET LOCAL ROLE eposta_gonderici;
    v_son := public.davet_anahtari_kaydet(9201, v_ozet);
    RESET ROLE;

    IF v_son IS NULL
       OR v_son < CURRENT_TIMESTAMP + INTERVAL '71 hours'
       OR v_son > CURRENT_TIMESTAMP + INTERVAL '73 hours'
    THEN
        RAISE EXCEPTION 'TEST 2 BASARISIZ: son tarih beklenen aralikta degil: %', v_son;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM public.kullanici
        WHERE kullanici_id = 9101
          AND davet_token_ozeti = v_ozet
          AND davet_son_tarih = v_son
    ) THEN
        RAISE EXCEPTION 'TEST 2 BASARISIZ: anahtar ozeti kullaniciya yazilmadi';
    END IF;

    RAISE NOTICE 'TEST 2 gecti: davet anahtari ozeti ve 72 saatlik son tarih yazildi';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 3: Şifresi olan hastaya (artık bildirim olan kayda) anahtar yazılamaz.
-- ---------------------------------------------------------------------
DO $$
BEGIN
    BEGIN
        SET LOCAL ROLE eposta_gonderici;
        PERFORM public.davet_anahtari_kaydet(9202, repeat('a', 64));
        RAISE EXCEPTION 'TEST 3 BASARISIZ: sifreli hastaya anahtar yazilabildi'
            USING ERRCODE = 'P0001';
    EXCEPTION WHEN invalid_parameter_value THEN
        NULL;
    END;
    RESET ROLE;

    RAISE NOTICE 'TEST 3 gecti: sifreli hastaya davet anahtari yazilamiyor';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 4: Göndericinin tablolara doğrudan erişimi yok.
-- ---------------------------------------------------------------------
DO $$
BEGIN
    BEGIN
        SET LOCAL ROLE eposta_gonderici;
        PERFORM 1 FROM public.kullanici LIMIT 1;
        RAISE EXCEPTION 'TEST 4 BASARISIZ: gonderici kullanici tablosunu okuyabildi'
            USING ERRCODE = 'P0001';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;

    BEGIN
        SET LOCAL ROLE eposta_gonderici;
        UPDATE public.eposta_kuyrugu SET durum = 'hata' WHERE eposta_id = 9201;
        RAISE EXCEPTION 'TEST 4 BASARISIZ: gonderici kuyrugu dogrudan guncelleyebildi'
            USING ERRCODE = 'P0001';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
    RESET ROLE;

    RAISE NOTICE 'TEST 4 gecti: gonderici tablolara dogrudan erisemiyor';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 5: Roller birbirinin fonksiyonunu çağıramaz.
-- ---------------------------------------------------------------------
DO $$
BEGIN
    BEGIN
        SET LOCAL ROLE uygulama;
        PERFORM public.eposta_bekleyenleri_al(1);
        RAISE EXCEPTION 'TEST 5 BASARISIZ: uygulama gonderici fonksiyonunu cagirabildi'
            USING ERRCODE = 'P0001';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;

    BEGIN
        SET LOCAL ROLE eposta_gonderici;
        PERFORM public.davet_kabul('TestAnahtari_0123456789abcdefXYZ', '$2b$12$' || repeat('b', 53), TRUE);
        RAISE EXCEPTION 'TEST 5 BASARISIZ: gonderici davet_kabul cagirabildi'
            USING ERRCODE = 'P0001';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
    RESET ROLE;

    RAISE NOTICE 'TEST 5 gecti: uygulama ve gonderici birbirinin fonksiyonlarini cagiramiyor';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 6: KVKK onayı olmadan ya da bcrypt olmayan özetle hesap açılamaz.
-- ---------------------------------------------------------------------
DO $$
BEGIN
    BEGIN
        EXECUTE format('SET LOCAL ROLE %I', current_setting('test.davet_rolu'));
        PERFORM public.davet_kabul('TestAnahtari_0123456789abcdefXYZ', '$2b$12$' || repeat('b', 53), FALSE);
        RAISE EXCEPTION 'TEST 6 BASARISIZ: KVKK onayi FALSE iken kabul edildi'
            USING ERRCODE = 'P0001';
    EXCEPTION WHEN invalid_parameter_value THEN
        NULL;
    END;

    BEGIN
        EXECUTE format('SET LOCAL ROLE %I', current_setting('test.davet_rolu'));
        PERFORM public.davet_kabul('TestAnahtari_0123456789abcdefXYZ', '$2b$12$' || repeat('b', 53), NULL);
        RAISE EXCEPTION 'TEST 6 BASARISIZ: KVKK onayi NULL iken kabul edildi'
            USING ERRCODE = 'P0001';
    EXCEPTION WHEN invalid_parameter_value THEN
        NULL;
    END;

    BEGIN
        EXECUTE format('SET LOCAL ROLE %I', current_setting('test.davet_rolu'));
        PERFORM public.davet_kabul('TestAnahtari_0123456789abcdefXYZ', 'duz_sifre', TRUE);
        RAISE EXCEPTION 'TEST 6 BASARISIZ: bcrypt olmayan ozet kabul edildi'
            USING ERRCODE = 'P0001';
    EXCEPTION WHEN invalid_parameter_value THEN
        NULL;
    END;
    RESET ROLE;

    IF NOT EXISTS (
        SELECT 1 FROM public.kullanici
        WHERE kullanici_id = 9101
          AND sifre_ozeti IS NULL
          AND davet_token_ozeti IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'TEST 6 BASARISIZ: reddedilen cagri hesabi degistirdi';
    END IF;

    RAISE NOTICE 'TEST 6 gecti: KVKK onayi ve bcrypt ozeti zorunlu';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 7: Yanlış anahtar NULL döner.
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v_sonuc INTEGER;
BEGIN
    EXECUTE format('SET LOCAL ROLE %I', current_setting('test.davet_rolu'));
    v_sonuc := public.davet_kabul('YanlisAnahtar_0123456789abcdefXYZ', '$2b$12$' || repeat('b', 53), TRUE);
    RESET ROLE;

    IF v_sonuc IS NOT NULL THEN
        RAISE EXCEPTION 'TEST 7 BASARISIZ: yanlis anahtar kabul edildi (%)', v_sonuc;
    END IF;

    RAISE NOTICE 'TEST 7 gecti: yanlis anahtar NULL dondu';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 8: Sahte geçici "kullanici" tablosu fonksiyonu kandıramaz;
--         doğru anahtarla hesap etkinleşir; KVKK onayı hem kullanıcıya hem
--         denetim kaydına (015 ile aynı biçimde) yazılır.
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v_sahte INTEGER;
    v_sonuc INTEGER;
BEGIN
    EXECUTE format('SET LOCAL ROLE %I', current_setting('test.davet_rolu'));

    -- Saldırgan, bildiği bir anahtarın özetini taşıyan sahte bir satır hazırlar
    CREATE TEMP TABLE kullanici (
        kullanici_id INTEGER,
        rol TEXT,
        aktif_mi BOOLEAN,
        sifre_ozeti TEXT,
        kvkk_onay_zamani TIMESTAMPTZ,
        davet_token_ozeti TEXT,
        davet_son_tarih TIMESTAMPTZ
    );
    INSERT INTO kullanici VALUES (
        1, 'hasta', TRUE, NULL, NULL,
        encode(sha256(convert_to('SahteAnahtar_0123456789abcdefXYZ', 'UTF8')), 'hex'),
        CURRENT_TIMESTAMP + INTERVAL '1 day'
    );

    v_sahte := public.davet_kabul('SahteAnahtar_0123456789abcdefXYZ', '$2b$12$' || repeat('b', 53), TRUE);
    v_sonuc := public.davet_kabul('TestAnahtari_0123456789abcdefXYZ', '$2b$12$' || repeat('b', 53), TRUE);

    DROP TABLE pg_temp.kullanici;
    RESET ROLE;

    IF v_sahte IS NOT NULL THEN
        RAISE EXCEPTION 'TEST 8 BASARISIZ: sahte gecici tablo fonksiyonu kandirdi (%)', v_sahte;
    END IF;

    IF v_sonuc IS DISTINCT FROM 9101 THEN
        RAISE EXCEPTION 'TEST 8 BASARISIZ: dogru anahtar kabul edilmedi (%)', v_sonuc;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM public.kullanici
        WHERE kullanici_id = 9101
          AND sifre_ozeti = '$2b$12$' || repeat('b', 53)
          AND kvkk_onay_zamani IS NOT NULL
          AND davet_token_ozeti IS NULL
          AND davet_son_tarih IS NULL
    ) THEN
        RAISE EXCEPTION 'TEST 8 BASARISIZ: hesap beklenen duruma gecmedi';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM public.denetim_kaydi
        WHERE islem_turu = 'davet_kabul'
          AND ilgili_kayit_id = '9101'
          AND kullanici_id = 9101
    ) THEN
        RAISE EXCEPTION 'TEST 8 BASARISIZ: davet_kabul denetim kaydi yazilmadi';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM public.denetim_kaydi
        WHERE islem_turu = 'kvkk_onayi'
          AND tablo_adi = 'kullanici'
          AND ilgili_kayit_id = '9101'
          AND kullanici_id = 9101
          AND yeni_deger = jsonb_build_object('onaylandi', TRUE)
    ) THEN
        RAISE EXCEPTION 'TEST 8 BASARISIZ: kvkk_onayi denetim kaydi 015 bicimiyle yazilmadi';
    END IF;

    RAISE NOTICE 'TEST 8 gecti: sahte tablo kandiramadi; hesap etkinlesti, KVKK onayi ve iki denetim kaydi yazildi';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 9: Anahtar tek kullanımlık.
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v_sonuc INTEGER;
BEGIN
    EXECUTE format('SET LOCAL ROLE %I', current_setting('test.davet_rolu'));
    v_sonuc := public.davet_kabul('TestAnahtari_0123456789abcdefXYZ', '$2b$12$' || repeat('c', 53), TRUE);
    RESET ROLE;

    IF v_sonuc IS NOT NULL THEN
        RAISE EXCEPTION 'TEST 9 BASARISIZ: ayni anahtar ikinci kez kabul edildi';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM public.kullanici
        WHERE kullanici_id = 9101
          AND sifre_ozeti = '$2b$12$' || repeat('b', 53)
    ) THEN
        RAISE EXCEPTION 'TEST 9 BASARISIZ: ikinci cagri sifreyi degistirdi';
    END IF;

    RAISE NOTICE 'TEST 9 gecti: anahtar tek kullanimlik';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 10: Süresi dolmuş anahtar kabul edilmez.
-- ---------------------------------------------------------------------
UPDATE public.kullanici
SET davet_token_ozeti = encode(sha256(convert_to('SuresiDolanAnahtar_0123456789', 'UTF8')), 'hex'),
    davet_son_tarih = CURRENT_TIMESTAMP - INTERVAL '1 hour'
WHERE kullanici_id = 9103;

DO $$
DECLARE
    v_sonuc INTEGER;
BEGIN
    EXECUTE format('SET LOCAL ROLE %I', current_setting('test.davet_rolu'));
    v_sonuc := public.davet_kabul('SuresiDolanAnahtar_0123456789', '$2b$12$' || repeat('d', 53), TRUE);
    RESET ROLE;

    IF v_sonuc IS NOT NULL THEN
        RAISE EXCEPTION 'TEST 10 BASARISIZ: suresi dolmus anahtar kabul edildi';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM public.kullanici
        WHERE kullanici_id = 9103 AND sifre_ozeti IS NULL
    ) THEN
        RAISE EXCEPTION 'TEST 10 BASARISIZ: suresi dolmus anahtar sifreyi degistirdi';
    END IF;

    RAISE NOTICE 'TEST 10 gecti: suresi dolmus anahtar reddedildi';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 11: Üç başarısız denemeden sonra durum "hata" olur; sonra kayıt
--          artık beklemediği için yeni sonuç yazılamaz.
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v1 TEXT;
    v2 TEXT;
    v3 TEXT;
    v_deneme INTEGER;
BEGIN
    SET LOCAL ROLE eposta_gonderici;
    v1 := public.eposta_sonucu_kaydet(9203, FALSE);
    v2 := public.eposta_sonucu_kaydet(9203, FALSE);
    v3 := public.eposta_sonucu_kaydet(9203, FALSE);
    RESET ROLE;

    SELECT deneme_sayisi INTO v_deneme
    FROM public.eposta_kuyrugu WHERE eposta_id = 9203;

    IF v1 <> 'bekliyor' OR v2 <> 'bekliyor' OR v3 <> 'hata' OR v_deneme <> 3 THEN
        RAISE EXCEPTION 'TEST 11 BASARISIZ: % / % / %, deneme=%', v1, v2, v3, v_deneme;
    END IF;

    BEGIN
        SET LOCAL ROLE eposta_gonderici;
        PERFORM public.eposta_sonucu_kaydet(9203, FALSE);
        RAISE EXCEPTION 'TEST 11 BASARISIZ: hata durumundaki kayda sonuc yazilabildi'
            USING ERRCODE = 'P0001';
    EXCEPTION WHEN no_data_found THEN
        NULL;
    END;
    RESET ROLE;

    RAISE NOTICE 'TEST 11 gecti: 3 basarisiz denemeden sonra durum hata';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 12: Başarılı gönderim "gönderildi" olarak kaydedilir.
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v_durum TEXT;
BEGIN
    SET LOCAL ROLE eposta_gonderici;
    v_durum := public.eposta_sonucu_kaydet(9201, TRUE);
    RESET ROLE;

    IF v_durum IS DISTINCT FROM U&'g\00F6nderildi'
       OR (SELECT durum FROM public.eposta_kuyrugu WHERE eposta_id = 9201)
          IS DISTINCT FROM U&'g\00F6nderildi'
    THEN
        RAISE EXCEPTION 'TEST 12 BASARISIZ: durum %', v_durum;
    END IF;

    RAISE NOTICE 'TEST 12 gecti: basarili gonderim kaydedildi';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 13 (yalnızca 015 kuruluysa): davet_kabul yetkisi kimlik rolüne
--          taşınmış; uygulama rolleri artık çağıramıyor; kimlik rolü
--          gönderici fonksiyonlarını çağıramıyor.
-- ---------------------------------------------------------------------
DO $$
BEGIN
    IF current_setting('test.davet_rolu') <> 'uygulama_kimlik_giris' THEN
        RAISE NOTICE 'TEST 13 atlandi: 015 kurulu degil (uygulama_kimlik_giris rolu yok)';
        RETURN;
    END IF;

    IF NOT has_function_privilege('uygulama_kimlik_giris',
                                  'public.davet_kabul(text,text,boolean)', 'EXECUTE') THEN
        RAISE EXCEPTION 'TEST 13 BASARISIZ: uygulama_kimlik_giris davet_kabul cagiramiyor '
                        '(015, 012 kurulmadan once mi calistirildi?)';
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'uygulama_giris')
       AND has_function_privilege('uygulama_giris',
                                  'public.davet_kabul(text,text,boolean)', 'EXECUTE') THEN
        RAISE EXCEPTION 'TEST 13 BASARISIZ: uygulama_giris hala davet_kabul cagirabiliyor';
    END IF;

    BEGIN
        SET LOCAL ROLE uygulama;
        PERFORM public.davet_kabul('YanlisAnahtar_0123456789abcdefXYZ', '$2b$12$' || repeat('e', 53), TRUE);
        RAISE EXCEPTION 'TEST 13 BASARISIZ: uygulama rolu davet_kabul cagirabildi (REVOKE islemedi)'
            USING ERRCODE = 'P0001';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;

    BEGIN
        SET LOCAL ROLE uygulama_kimlik_giris;
        PERFORM public.eposta_bekleyenleri_al(1);
        RAISE EXCEPTION 'TEST 13 BASARISIZ: kimlik rolu gonderici fonksiyonunu cagirabildi'
            USING ERRCODE = 'P0001';
    EXCEPTION WHEN insufficient_privilege THEN
        NULL;
    END;
    RESET ROLE;

    RAISE NOTICE 'TEST 13 gecti: davet_kabul yalnizca kimlik rolunde; uygulama rolleri cagiramiyor';
END
$$;

DO $$
BEGIN
    IF current_setting('test.davet_rolu') = 'uygulama_kimlik_giris' THEN
        RAISE NOTICE 'TUM TESTLER GECTI (13/13, davet_kabul rolu: uygulama_kimlik_giris)';
    ELSE
        RAISE NOTICE 'TUM TESTLER GECTI (12/12, 015 kurulu degil, davet_kabul rolu: uygulama)';
    END IF;
END
$$;

ROLLBACK;