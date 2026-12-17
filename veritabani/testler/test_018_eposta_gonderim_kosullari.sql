-- test_018_eposta_gonderim_kosullari.sql
-- 018: iptal durumu, eposta_gonderim_denetle, yetkiler ve RLS politikası.
-- Her şey tek işlemde yapılır ve sonunda ROLLBACK edilir; veritabanında iz kalmaz.
-- bcrypt örneği chr(36) ile kurulur ($ işaretleri dolar tırnağıyla karışmasın).
--
-- Çalıştırma:
--   docker exec -i KONTEYNER psql -U postgres -d vtys -v ON_ERROR_STOP=1 < veritabani/testler/test_018_eposta_gonderim_kosullari.sql

BEGIN;

-- ---------------------------------------------------------------------
-- Hazırlık: hekim, davetli hasta (şifre ve KVKK onayı yok), pasif hasta, sorgu
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v_bcrypt TEXT := chr(36) || '2b' || chr(36) || '12' || chr(36) || repeat('a', 53);
    v_hekim INTEGER;
    v_hasta INTEGER;
    v_pasif INTEGER;
    v_sorgu BIGINT;
BEGIN
    INSERT INTO public.kullanici (ad_soyad, eposta, sifre_ozeti, rol, aktif_mi, olusturma_zamani)
    VALUES ('Test018 Hekim', 'test018.hekim@ornek.invalid', v_bcrypt, 'hekim', TRUE, CURRENT_TIMESTAMP)
    RETURNING kullanici_id INTO v_hekim;

    INSERT INTO public.kullanici (ad_soyad, eposta, sifre_ozeti, rol, aktif_mi, olusturma_zamani)
    VALUES ('Test018 Davetli', 'test018.davetli@ornek.invalid', NULL, 'hasta', TRUE, CURRENT_TIMESTAMP)
    RETURNING kullanici_id INTO v_hasta;

    INSERT INTO public.kullanici (ad_soyad, eposta, sifre_ozeti, rol, aktif_mi, olusturma_zamani)
    VALUES ('Test018 Pasif', 'test018.pasif@ornek.invalid', v_bcrypt, 'hasta', FALSE, CURRENT_TIMESTAMP)
    RETURNING kullanici_id INTO v_pasif;

    INSERT INTO public.sorgu (sorgu_kaynagi, sonuc_sayisi, hekim_id)
    VALUES (U&'y\00FCklenen', 10, v_hekim)
    RETURNING sorgu_id INTO v_sorgu;

    PERFORM set_config('test018.hekim', v_hekim::TEXT, TRUE);
    PERFORM set_config('test018.hasta', v_hasta::TEXT, TRUE);
    PERFORM set_config('test018.pasif', v_pasif::TEXT, TRUE);
    PERFORM set_config('test018.sorgu', v_sorgu::TEXT, TRUE);
END
$$;

-- ---------------------------------------------------------------------
-- TEST 1: "iptal" kabul ediliyor, tanımsız durum hâlâ reddediliyor
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v_hasta INTEGER := current_setting('test018.hasta')::INTEGER;
BEGIN
    INSERT INTO public.eposta_kuyrugu (tur, durum, deneme_sayisi, zaman, alici_kullanici_id)
    VALUES ('bildirim', 'iptal', 0, CURRENT_TIMESTAMP, v_hasta);

    BEGIN
        INSERT INTO public.eposta_kuyrugu (tur, durum, deneme_sayisi, zaman, alici_kullanici_id)
        VALUES ('bildirim', 'tanimsiz', 0, CURRENT_TIMESTAMP, v_hasta);
        RAISE EXCEPTION 'TEST 1 BASARISIZ: tanimsiz durum kabul edildi';
    EXCEPTION
        WHEN check_violation THEN NULL;
    END;

    DELETE FROM public.eposta_kuyrugu
    WHERE alici_kullanici_id = v_hasta;

    RAISE NOTICE 'TEST 1 gecti: iptal kabul ediliyor, tanimsiz durum reddediliyor';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 2: Yetkiler ve sahiplik
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v_sahip TEXT;
    v_definer BOOLEAN;
BEGIN
    SELECT r.rolname, p.prosecdef
    INTO v_sahip, v_definer
    FROM pg_proc AS p
    JOIN pg_roles AS r ON r.oid = p.proowner
    WHERE p.oid = 'public.eposta_gonderim_denetle(integer)'::regprocedure;

    IF v_sahip IS DISTINCT FROM 'eposta_gonderim_sahibi' OR v_definer IS NOT TRUE THEN
        RAISE EXCEPTION 'TEST 2 BASARISIZ: sahip % / security definer %', v_sahip, v_definer;
    END IF;

    IF NOT has_function_privilege('eposta_gonderici', 'public.eposta_gonderim_denetle(integer)', 'EXECUTE') THEN
        RAISE EXCEPTION 'TEST 2 BASARISIZ: gonderici fonksiyonu cagiramiyor';
    END IF;

    IF has_function_privilege('uygulama', 'public.eposta_gonderim_denetle(integer)', 'EXECUTE') THEN
        RAISE EXCEPTION 'TEST 2 BASARISIZ: uygulama rolu fonksiyonu cagirabiliyor';
    END IF;

    IF has_any_column_privilege('eposta_gonderici', 'public.paylasim', 'SELECT') THEN
        RAISE EXCEPTION 'TEST 2 BASARISIZ: gonderici paylasim tablosunu dogrudan okuyabiliyor';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'paylasim'
          AND policyname = 'eg_paylasim_durum'
          AND 'eposta_gonderim_sahibi' = ANY (roles)
    ) THEN
        RAISE EXCEPTION 'TEST 2 BASARISIZ: eg_paylasim_durum politikasi yok';
    END IF;

    RAISE NOTICE 'TEST 2 gecti: sahip, security definer, yetkiler ve politika dogru';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 3: Etkin paylaşım + davetli hasta (KVKK onayı yok) -> gönderilir
--         (RLS politikası ve 015'teki KVKK politikasının bu role
--          uygulanmadığı burada sınanır)
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v_hekim INTEGER := current_setting('test018.hekim')::INTEGER;
    v_hasta INTEGER := current_setting('test018.hasta')::INTEGER;
    v_sorgu BIGINT := current_setting('test018.sorgu')::BIGINT;
    v_paylasim BIGINT;
    v_eposta INTEGER;
    v_sonuc BOOLEAN;
    v_durum TEXT;
BEGIN
    INSERT INTO public.paylasim (hekim_notu, kontrol_onerisi, paylasim_zamani, aktif_mi, sorgu_id, hasta_id, hekim_id)
    VALUES ('not', 'kontrol', CURRENT_TIMESTAMP, TRUE, v_sorgu, v_hasta, v_hekim)
    RETURNING paylasim_id INTO v_paylasim;

    -- 009'daki tetikleyici kuyruk kaydını açmış olmalı
    SELECT q.eposta_id INTO v_eposta
    FROM public.eposta_kuyrugu AS q
    WHERE q.paylasim_id = v_paylasim;

    IF v_eposta IS NULL THEN
        RAISE EXCEPTION 'TEST 3 BASARISIZ: tetikleyici kuyruk kaydi acmadi';
    END IF;

    EXECUTE 'SET LOCAL ROLE eposta_gonderici';
    v_sonuc := public.eposta_gonderim_denetle(v_eposta);
    EXECUTE 'RESET ROLE';

    SELECT q.durum INTO v_durum FROM public.eposta_kuyrugu AS q WHERE q.eposta_id = v_eposta;

    IF v_sonuc IS NOT TRUE OR v_durum <> 'bekliyor' THEN
        RAISE EXCEPTION 'TEST 3 BASARISIZ: sonuc %, durum %', v_sonuc, v_durum;
    END IF;

    PERFORM set_config('test018.paylasim', v_paylasim::TEXT, TRUE);
    PERFORM set_config('test018.eposta', v_eposta::TEXT, TRUE);

    RAISE NOTICE 'TEST 3 gecti: etkin paylasimin davet e-postasi gonderilebilir';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 4: Paylaşım geri alındı -> iptal, deneme sayısı değişmez
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v_paylasim BIGINT := current_setting('test018.paylasim')::BIGINT;
    v_eposta INTEGER := current_setting('test018.eposta')::INTEGER;
    v_sonuc BOOLEAN;
    v_durum TEXT;
    v_deneme INTEGER;
BEGIN
    UPDATE public.paylasim SET aktif_mi = FALSE WHERE paylasim_id = v_paylasim;

    EXECUTE 'SET LOCAL ROLE eposta_gonderici';
    v_sonuc := public.eposta_gonderim_denetle(v_eposta);
    EXECUTE 'RESET ROLE';

    SELECT q.durum, q.deneme_sayisi INTO v_durum, v_deneme
    FROM public.eposta_kuyrugu AS q WHERE q.eposta_id = v_eposta;

    IF v_sonuc IS NOT FALSE OR v_durum <> 'iptal' OR v_deneme <> 0 THEN
        RAISE EXCEPTION 'TEST 4 BASARISIZ: sonuc %, durum %, deneme %', v_sonuc, v_durum, v_deneme;
    END IF;

    RAISE NOTICE 'TEST 4 gecti: geri alinan paylasimin e-postasi iptal edildi';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 5: İptal edilmiş kayıt yeniden denetlenemez (P0002)
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v_eposta INTEGER := current_setting('test018.eposta')::INTEGER;
    v_hata BOOLEAN := FALSE;
BEGIN
    EXECUTE 'SET LOCAL ROLE eposta_gonderici';
    BEGIN
        PERFORM public.eposta_gonderim_denetle(v_eposta);
    EXCEPTION
        WHEN no_data_found THEN v_hata := TRUE;
    END;
    EXECUTE 'RESET ROLE';

    IF NOT v_hata THEN
        RAISE EXCEPTION 'TEST 5 BASARISIZ: iptal edilmis kayit yeniden denetlendi';
    END IF;

    RAISE NOTICE 'TEST 5 gecti: iptal edilmis kayit yeniden denetlenemiyor';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 6: Pasif hasta (paylaşımsız kayıt) -> iptal
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v_pasif INTEGER := current_setting('test018.pasif')::INTEGER;
    v_eposta INTEGER;
    v_sonuc BOOLEAN;
    v_durum TEXT;
BEGIN
    INSERT INTO public.eposta_kuyrugu (tur, durum, deneme_sayisi, zaman, alici_kullanici_id)
    VALUES ('bildirim', 'bekliyor', 0, CURRENT_TIMESTAMP, v_pasif)
    RETURNING eposta_id INTO v_eposta;

    EXECUTE 'SET LOCAL ROLE eposta_gonderici';
    v_sonuc := public.eposta_gonderim_denetle(v_eposta);
    EXECUTE 'RESET ROLE';

    SELECT q.durum INTO v_durum FROM public.eposta_kuyrugu AS q WHERE q.eposta_id = v_eposta;

    IF v_sonuc IS NOT FALSE OR v_durum <> 'iptal' THEN
        RAISE EXCEPTION 'TEST 6 BASARISIZ: sonuc %, durum %', v_sonuc, v_durum;
    END IF;

    RAISE NOTICE 'TEST 6 gecti: pasif hastanin e-postasi iptal edildi';
END
$$;

-- ---------------------------------------------------------------------
-- TEST 7: Etkin hasta, paylaşımsız kayıt -> gönderilir
-- ---------------------------------------------------------------------
DO $$
DECLARE
    v_hasta INTEGER := current_setting('test018.hasta')::INTEGER;
    v_eposta INTEGER;
    v_sonuc BOOLEAN;
BEGIN
    INSERT INTO public.eposta_kuyrugu (tur, durum, deneme_sayisi, zaman, alici_kullanici_id)
    VALUES ('davet', 'bekliyor', 0, CURRENT_TIMESTAMP, v_hasta)
    RETURNING eposta_id INTO v_eposta;

    EXECUTE 'SET LOCAL ROLE eposta_gonderici';
    v_sonuc := public.eposta_gonderim_denetle(v_eposta);
    EXECUTE 'RESET ROLE';

    IF v_sonuc IS NOT TRUE THEN
        RAISE EXCEPTION 'TEST 7 BASARISIZ: etkin hastanin paylasimsiz kaydi iptal edildi';
    END IF;

    RAISE NOTICE 'TEST 7 gecti: etkin hastanin paylasimsiz kaydi gonderilebilir';
    RAISE NOTICE 'TUM TESTLER GECTI (7/7)';
END
$$;

ROLLBACK;