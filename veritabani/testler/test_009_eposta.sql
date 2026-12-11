-- test_009_eposta.sql
-- 009 e-posta kuyruğu tetikleyicisinin testi (6 test).
-- Paylaşımlar uygulama rolüyle ve 008'deki paylasim_olustur fonksiyonuyla yapılır;
-- sonuçlar yönetici yetkisiyle otomatik doğrulanır. Sonunda ROLLBACK ile hiçbir veri kalmaz.
-- Bir test başarısız olursa betik "KALDI" hatasıyla durur.
-- Çalıştırma: docker exec -i vtys-test psql -U postgres -d vtys -v ON_ERROR_STOP=1 < veritabani/testler/test_009_eposta.sql

BEGIN;

-- Hazırlık: test hekimi ve şifresi olan (kayıtlı) bir hasta. Yönetici yetkisiyle eklenir.
-- Davetli hasta elle eklenmez: paylasim_olustur fonksiyonu hesabı kendisi açmalı.
INSERT INTO public.kullanici
    (kullanici_id, ad_soyad, eposta, sifre_ozeti, rol, aktif_mi, olusturma_zamani)
VALUES
    (9001, 'Test Hekim',    'hekim@test.local', 'ozet', 'hekim', TRUE, CURRENT_TIMESTAMP),
    (9002, 'Kayitli Hasta', 'hasta@test.local', 'ozet', 'hasta', TRUE, CURRENT_TIMESTAMP);

-- Uygulama rolüne geç: yetkiler ve satır güvenliği (RLS) artık devrede
SET LOCAL ROLE uygulama;
SET LOCAL app.kullanici_id = '9001';
SET LOCAL app.rol = 'hekim';

INSERT INTO public.sorgu (sorgu_kaynagi, sonuc_sayisi, hekim_id)
VALUES (U&'y\00FCklenen', 10, 9001);

-- Test 1: kayıtlı hastaya paylaşım (beklenen: bildirim)
SELECT public.paylasim_olustur(9001, currval('public.sorgu_sorgu_id_seq'), 'hasta@test.local')
    AS test1_paylasim_id;

-- Test 2: hesabı olmayan e-postaya paylaşım (beklenen: hesap açılır, davet)
SELECT public.paylasim_olustur(9001, currval('public.sorgu_sorgu_id_seq'), 'davetli@test.local',
                               NULL, NULL, 'Davetli Hasta')
    AS test2_paylasim_id;

-- Test 3: uygulama rolü kuyruğa doğrudan yazamamalı
DO $$
BEGIN
    INSERT INTO public.eposta_kuyrugu (tur, durum, deneme_sayisi, zaman, alici_kullanici_id)
    VALUES ('bildirim', 'bekliyor', 0, CURRENT_TIMESTAMP, 9002);
    RAISE EXCEPTION 'Test 3 KALDI: uygulama rolü kuyruğa doğrudan yazabildi';
EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'Test 3 GEÇTİ: uygulama rolü kuyruğa doğrudan yazamıyor';
END $$;

-- Test 4: uygulama rolü paylaşım tablosuna doğrudan yazamamalı (yalnızca fonksiyonla)
DO $$
BEGIN
    INSERT INTO public.paylasim (paylasim_zamani, aktif_mi, sorgu_id, hasta_id, hekim_id)
    VALUES (CURRENT_TIMESTAMP, TRUE, currval('public.sorgu_sorgu_id_seq'), 9002, 9001);
    RAISE EXCEPTION 'Test 4 KALDI: uygulama rolü paylaşım tablosuna doğrudan yazabildi';
EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'Test 4 GEÇTİ: paylaşım yalnızca paylasim_olustur fonksiyonuyla yapılabiliyor';
END $$;

-- Test 5: geçici tablo saldırısı
-- Uygulama rolü "kullanici" adında geçici bir tablo açıp kayıtlı hastayı şifresiz gösteriyor.
-- search_path sabitlenmeseydi tetikleyici bu sahte tabloyu okuyup "davet" üretirdi.
DO $$
BEGIN
    CREATE TEMP TABLE kullanici (kullanici_id INTEGER, sifre_ozeti TEXT);
    INSERT INTO pg_temp.kullanici VALUES (9002, NULL);
    RAISE NOTICE 'Test 5 hazırlık: sahte geçici kullanici tablosu oluşturuldu';
EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'Test 5 hazırlık: uygulama rolü geçici tablo açamıyor (saldırı yolu zaten kapalı)';
END $$;

-- Test 5 için yeni sorgu: aynı sorgu aynı hastayla ikinci kez aktif paylaşılamaz (uq_aktif_paylasim)
INSERT INTO public.sorgu (sorgu_kaynagi, sonuc_sayisi, hekim_id)
VALUES (U&'y\00FCklenen', 10, 9001);

SELECT public.paylasim_olustur(9001, currval('public.sorgu_sorgu_id_seq'), 'hasta@test.local')
    AS test5_paylasim_id;

RESET ROLE;

-- Doğrulamalar (yönetici yetkisiyle). Oturumda sahte geçici tablo olabileceği için
-- bütün tablo adları public. ile yazılır.
DO $$
DECLARE
    v_tur     TEXT;
    v_durum   TEXT;
    v_deneme  INTEGER;
    v_sifre   TEXT;
    v_rol     TEXT;
    v_sayi    INTEGER;
    v_davet   INTEGER;
BEGIN
    -- Test 1: kayıtlı hastanın ilk kuyruk kaydı bildirim, bekliyor, deneme 0, doğru paylaşıma bağlı
    SELECT e.tur, e.durum, e.deneme_sayisi
    INTO v_tur, v_durum, v_deneme
    FROM public.eposta_kuyrugu e
    JOIN public.kullanici u ON u.kullanici_id = e.alici_kullanici_id
    JOIN public.paylasim p ON p.paylasim_id = e.paylasim_id
                          AND p.hasta_id = e.alici_kullanici_id
    WHERE u.eposta = 'hasta@test.local'
    ORDER BY e.eposta_id
    LIMIT 1;

    IF NOT FOUND OR v_tur <> 'bildirim' OR v_durum <> 'bekliyor' OR v_deneme <> 0 THEN
        RAISE EXCEPTION 'Test 1 KALDI: tur=%, durum=%, deneme=%', v_tur, v_durum, v_deneme;
    END IF;
    RAISE NOTICE 'Test 1 GEÇTİ: kayıtlı hastaya bildirim kuyruğa eklendi';

    -- Test 2: davetli hasta hesabı açıldı (hasta rolü, şifresiz) ve kuyrukta tek bir davet var
    SELECT u.rol, u.sifre_ozeti, e.tur, e.durum, e.deneme_sayisi
    INTO v_rol, v_sifre, v_tur, v_durum, v_deneme
    FROM public.kullanici u
    JOIN public.eposta_kuyrugu e ON e.alici_kullanici_id = u.kullanici_id
    JOIN public.paylasim p ON p.paylasim_id = e.paylasim_id
                          AND p.hasta_id = u.kullanici_id
    WHERE u.eposta = 'davetli@test.local';

    IF NOT FOUND OR v_rol <> 'hasta' OR v_sifre IS NOT NULL
       OR v_tur <> 'davet' OR v_durum <> 'bekliyor' OR v_deneme <> 0 THEN
        RAISE EXCEPTION 'Test 2 KALDI: rol=%, sifre_bos=%, tur=%, durum=%, deneme=%',
            v_rol, (v_sifre IS NULL), v_tur, v_durum, v_deneme;
    END IF;
    RAISE NOTICE 'Test 2 GEÇTİ: davetli hasta hesabı açıldı ve davet kuyruğa eklendi';

    -- Her paylaşım için kuyrukta tam bir kayıt olmalı (3 paylaşım → 3 kayıt)
    SELECT COUNT(*) INTO v_sayi
    FROM public.paylasim p
    WHERE p.hekim_id = 9001
      AND (SELECT COUNT(*) FROM public.eposta_kuyrugu e
           WHERE e.paylasim_id = p.paylasim_id) <> 1;

    IF v_sayi <> 0 THEN
        RAISE EXCEPTION 'KALDI: % paylaşımın kuyrukta tam bir kaydı yok', v_sayi;
    END IF;

    -- Test 5: kayıtlı hastanın iki kaydı da bildirim olmalı (sahte tablo etkili olmamalı)
    SELECT COUNT(*), COUNT(*) FILTER (WHERE e.tur <> 'bildirim')
    INTO v_sayi, v_davet
    FROM public.eposta_kuyrugu e
    JOIN public.kullanici u ON u.kullanici_id = e.alici_kullanici_id
    WHERE u.eposta = 'hasta@test.local';

    IF v_sayi <> 2 OR v_davet <> 0 THEN
        RAISE EXCEPTION 'Test 5 KALDI: kayıt=%, bildirim olmayan=% (sahte tablo okundu)', v_sayi, v_davet;
    END IF;
    RAISE NOTICE 'Test 5 GEÇTİ: sahte geçici tablo tetikleyiciyi etkilemedi';
END $$;

-- Test 6: geçersiz durum değeri reddedilmeli
DO $$
BEGIN
    UPDATE public.eposta_kuyrugu SET durum = 'gonderildi';
    RAISE EXCEPTION 'Test 6 KALDI: geçersiz durum değeri kabul edildi';
EXCEPTION WHEN check_violation THEN
    RAISE NOTICE 'Test 6 GEÇTİ: geçersiz durum değeri reddedildi';
END $$;

ROLLBACK;