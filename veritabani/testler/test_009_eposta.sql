-- test_009_eposta.sql
-- 009 e-posta kuyruğu tetikleyicisinin testi.
-- Uygulama rolüyle (uygulama) paylaşım ekler; sonunda ROLLBACK ile hiçbir veri kalmaz.
-- Çalıştırma: docker exec -i vtys-test psql -U postgres -v ON_ERROR_STOP=1 < veritabani/testler/test_009_eposta.sql

BEGIN;

-- Test kullanıcıları (yönetici yetkisiyle eklenir)
INSERT INTO kullanici
    (kullanici_id, ad_soyad, eposta, sifre_ozeti, rol, aktif_mi, olusturma_zamani)
VALUES
    (9001, 'Test Hekim',    'hekim@test.local',   'ozet', 'hekim', TRUE, CURRENT_TIMESTAMP),
    (9002, 'Kayitli Hasta', 'hasta@test.local',   'ozet', 'hasta', TRUE, CURRENT_TIMESTAMP),
    (9003, 'Davetli Hasta', 'davetli@test.local', NULL,   'hasta', TRUE, CURRENT_TIMESTAMP);

-- Uygulama rolüne geç: yetkiler ve satır güvenliği (RLS) artık devrede
SET LOCAL ROLE uygulama;
SET LOCAL app.kullanici_id = '9001';

INSERT INTO sorgu (sorgu_kaynagi, sonuc_sayisi, hekim_id)
VALUES (U&'y\00FCklenen', 10, 9001);

-- Test 1 ve 2: iki paylaşım, biri kayıtlı biri davetli hastaya
INSERT INTO paylasim (paylasim_zamani, aktif_mi, sorgu_id, hasta_id, hekim_id)
VALUES
    (CURRENT_TIMESTAMP, TRUE, currval('sorgu_sorgu_id_seq'), 9002, 9001),
    (CURRENT_TIMESTAMP, TRUE, currval('sorgu_sorgu_id_seq'), 9003, 9001);

-- Test 3: uygulama rolü kuyruğa doğrudan yazamamalı
DO $$
BEGIN
    INSERT INTO eposta_kuyrugu (tur, durum, deneme_sayisi, zaman, alici_kullanici_id)
    VALUES ('bildirim', 'bekliyor', 0, CURRENT_TIMESTAMP, 9002);
    RAISE EXCEPTION 'KALDI: uygulama rolü kuyruğa doğrudan yazabildi';
EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'Test 3 GEÇTİ: uygulama rolü kuyruğa doğrudan yazamıyor';
END $$;

RESET ROLE;

-- Test 1 ve 2'nin sonucu: kuyrukta ne var?
SELECT e.eposta_id, e.tur, e.durum, e.deneme_sayisi,
       k.ad_soyad AS alici, e.paylasim_id
FROM eposta_kuyrugu e
JOIN kullanici k ON k.kullanici_id = e.alici_kullanici_id
ORDER BY e.eposta_id;

-- Test 4: geçersiz durum değeri reddedilmeli
DO $$
BEGIN
    UPDATE eposta_kuyrugu SET durum = 'gonderildi';
    RAISE EXCEPTION 'KALDI: geçersiz durum değeri kabul edildi';
EXCEPTION WHEN check_violation THEN
    RAISE NOTICE 'Test 4 GEÇTİ: geçersiz durum değeri reddedildi';
END $$;

ROLLBACK;