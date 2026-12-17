-- =====================================================================
-- Veritabanı parmak izi (FR-55 yedekleme doğrulaması)
--
-- Amaç: Yedeklenen veritabanı ile geri yüklenen veritabanının birebir
-- aynı olduğunu göstermek. Çıktı düz metindir; iki çıktı diff ile
-- karşılaştırılır. Her bölüm ada göre sıralanır (nesne numarasına, yani
-- OID'ye göre değil: geri yükleme nesnelere yeni numara verir).
--
-- Tablo listesi elle yazılmaz, katalogdan okunur: yeni bir SQL dosyası
-- tablo eklediğinde bu betik değişmeden doğrulamaya katılır.
--
-- Çalıştırma: psql -X -q -At -F '|' -v ON_ERROR_STOP=1 -d vtys < parmak_izi.sql
-- Süper kullanıcıyla çalıştırılmalıdır (tüm satırları görmek için).
-- =====================================================================

-- Nesne adları her zaman şema adıyla yazılsın (public.goruntu gibi).
SET search_path = pg_catalog;
-- Satır düzeyi güvenlik bir satırı gizleyecek olursa sessizce eksik
-- saymak yerine hata ver.
SET row_security = off;
-- Tarih, saat ve ondalık sayıların metne çevrilmesi iki sunucuda aynı olsun.
SET TIME ZONE 'UTC';
SET DateStyle = 'ISO, YMD';
SET IntervalStyle = 'postgres';
SET extra_float_digits = 1;
SET bytea_output = 'hex';

\echo '## ozet'
SELECT ad, sayi
FROM (VALUES
    (1, 'goruntu',    (SELECT count(*) FROM public.goruntu)),
    (2, 'kopya',      (SELECT count(*) FROM public.goruntu WHERE kopya_mi)),
    (3, 'aranabilir', (SELECT count(*) FROM public.goruntu WHERE NOT kopya_mi)),
    (4, 'vektor',     (SELECT count(*) FROM public.goruntu_vektoru))
) AS s(sira, ad, sayi)
ORDER BY sira;

\echo '## tablolar: ad | satir sayisi | icerik ozeti'
-- Her satırın MD5'i alınır, özetler sıralanıp birleştirilir ve bunun da
-- MD5'i alınır. Sıralama sayesinde satırların diskteki sırası sonucu
-- etkilemez; tek bir değer değişse özet değişir.
SELECT format(
    'SELECT %L, count(*), md5(coalesce(string_agg(md5(t::text), '''' ORDER BY md5(t::text)), '''')) FROM %I.%I AS t',
    n.nspname || '.' || c.relname, n.nspname, c.relname)
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE c.relkind = 'r'
  AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg\_%'
ORDER BY n.nspname, c.relname
\gexec

\echo '## gerceklestirilmis gorunumler: ad | dolu mu'
-- İçerik karşılaştırılmaz: türetilmiş veridir ve pg_restore geri
-- yüklerken sorguyu güncel tablolar üzerinde yeniden çalıştırır.
SELECT c.oid::regclass, c.relispopulated
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE c.relkind = 'm'
  AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg\_%'
ORDER BY c.oid::regclass::text;

\echo '## diziler: ad | son deger'
SELECT schemaname || '.' || sequencename, last_value
FROM pg_sequences
WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
  AND schemaname NOT LIKE 'pg\_%'
ORDER BY 1;

\echo '## sutunlar: nesne | sutun | tip | bos olamaz | varsayilan'
SELECT c.oid::regclass, a.attname, format_type(a.atttypid, a.atttypmod),
       a.attnotnull, pg_get_expr(d.adbin, d.adrelid)
FROM pg_attribute AS a
JOIN pg_class AS c ON c.oid = a.attrelid
JOIN pg_namespace AS n ON n.oid = c.relnamespace
LEFT JOIN pg_attrdef AS d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
WHERE c.relkind IN ('r', 'v', 'm', 'p')
  AND a.attnum > 0
  AND NOT a.attisdropped
  AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg\_%'
ORDER BY c.oid::regclass::text, a.attnum;

\echo '## gorunum tanimlari: ad | tanim ozeti'
SELECT c.oid::regclass, md5(pg_get_viewdef(c.oid))
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE c.relkind IN ('v', 'm')
  AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg\_%'
ORDER BY c.oid::regclass::text;

\echo '## kisitlar: tablo | ad | tur | tanim (tip donusumleri ve parantezler cikarilmis)'
-- pg_dump kısıtı metne çevirip yazar, geri yükleme bu metni yeniden
-- ayrıştırır. Bu gidiş-dönüşte tip dönüşümlerinin yeri değişebilir:
--   ANY ((ARRAY['a'::character varying])::text[])
--   ANY (ARRAY[('a'::character varying)::text])
-- İkisi aynı anlamdadır. Yazılışı değil içeriği karşılaştırmak için
-- tip dönüşümleri ve parantezler çıkarılır.
SELECT co.conrelid::regclass, co.conname, co.contype,
       translate(
           regexp_replace(pg_get_constraintdef(co.oid),
                          '::(character varying|text)(\[\])?', '', 'g'),
           '()', '')
FROM pg_constraint AS co
JOIN pg_namespace AS n ON n.oid = co.connamespace
WHERE co.conrelid <> 0
  AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg\_%'
ORDER BY co.conrelid::regclass::text, co.conname;

\echo '## indeksler: ad | tanim'
SELECT schemaname || '.' || indexname, indexdef
FROM pg_indexes
WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
  AND schemaname NOT LIKE 'pg\_%'
ORDER BY 1;

\echo '## tetikleyiciler: tablo | ad | durum | tanim'
SELECT t.tgrelid::regclass, t.tgname, t.tgenabled, pg_get_triggerdef(t.oid)
FROM pg_trigger AS t
WHERE NOT t.tgisinternal
ORDER BY t.tgrelid::regclass::text, t.tgname;

\echo '## politikalar (RLS): tablo | ad | tur | roller | komut | kosul | ekleme kosulu'
SELECT schemaname || '.' || tablename, policyname, permissive, roles,
       cmd, qual, with_check
FROM pg_policies
ORDER BY 1, 2;

-- Yetki listeleri hakkında: Liste boşsa (NULL) "varsayılan yetkiler
-- geçerli" demektir. GRANT/REVOKE yapılmış bir nesnede PostgreSQL
-- varsayılanı açıkça yazar; pg_dump ise varsayılana eşit yetkiyi yedeğe
-- hiç yazmaz, nesne boş listeyle geri gelir. Anlamları aynı olduğundan
-- boş liste acldefault() ile gerçek varsayılan değerine çevrilir.

\echo '## fonksiyonlar: imza | sahip | security definer | ayarlar | yetkiler | govde ozeti'
-- Sahip ve SECURITY DEFINER bilgisi güvenlik açısından kritiktir:
-- sahip değişirse fonksiyon başka bir rolün yetkisiyle çalışır.
SELECT p.oid::regprocedure,
       pg_get_userbyid(p.proowner),
       p.prosecdef,
       array_to_string(p.proconfig, ','),
       (SELECT string_agg(x::text, ',' ORDER BY x::text)
        FROM unnest(coalesce(p.proacl, acldefault('f', p.proowner))) AS x),
       md5(pg_get_functiondef(p.oid))
FROM pg_proc AS p
JOIN pg_namespace AS n ON n.oid = p.pronamespace
WHERE p.prokind IN ('f', 'p')
  AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg\_%'
  -- pgvector gibi uzantıların kendi fonksiyonları hariç
  AND NOT EXISTS (
      SELECT 1 FROM pg_depend AS d
      WHERE d.classid = 'pg_proc'::regclass
        AND d.objid = p.oid
        AND d.deptype = 'e')
ORDER BY p.oid::regprocedure::text;

\echo '## nesne yetkileri: nesne | tur | RLS acik | RLS zorunlu | sahip | yetkiler'
SELECT c.oid::regclass, c.relkind, c.relrowsecurity, c.relforcerowsecurity,
       pg_get_userbyid(c.relowner),
       (SELECT string_agg(x::text, ',' ORDER BY x::text)
        FROM unnest(coalesce(
            c.relacl,
            acldefault(CASE WHEN c.relkind = 'S' THEN 's' ELSE 'r' END::"char", c.relowner)
        )) AS x)
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'v', 'm', 'S', 'f', 'p')
  AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg\_%'
ORDER BY c.oid::regclass::text;

\echo '## sutun yetkileri: tablo | sutun | yetkiler'
-- Sütun yetkilerinde varsayılan boş listedir; NULL satırlar zaten alınmaz.
SELECT a.attrelid::regclass, a.attname,
       (SELECT string_agg(x::text, ',' ORDER BY x::text) FROM unnest(a.attacl) AS x)
FROM pg_attribute AS a
JOIN pg_class AS c ON c.oid = a.attrelid
JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE a.attacl IS NOT NULL
  AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg\_%'
ORDER BY a.attrelid::regclass::text, a.attname;

\echo '## semalar: ad | sahip | yetkiler'
SELECT n.nspname, pg_get_userbyid(n.nspowner),
       (SELECT string_agg(x::text, ',' ORDER BY x::text)
        FROM unnest(coalesce(n.nspacl, acldefault('n', n.nspowner))) AS x)
FROM pg_namespace AS n
WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg\_%'
ORDER BY 1;

\echo '## veritabani: ad | sahip | kodlama | siralama | yetkiler'
SELECT d.datname, pg_get_userbyid(d.datdba), pg_encoding_to_char(d.encoding),
       d.datcollate,
       (SELECT string_agg(x::text, ',' ORDER BY x::text)
        FROM unnest(coalesce(d.datacl, acldefault('d', d.datdba))) AS x)
FROM pg_database AS d
WHERE d.datname = current_database();

\echo '## veritabani ayarlari: rol | ayarlar'
SELECT pg_get_userbyid(s.setrole), array_to_string(s.setconfig, ',')
FROM pg_db_role_setting AS s
JOIN pg_database AS d ON d.oid = s.setdatabase
WHERE d.datname = current_database()
ORDER BY 1;

\echo '## uzantilar: ad | surum'
SELECT extname, extversion
FROM pg_extension
ORDER BY 1;

\echo '## roller: ad | super | inherit | rol olusturur | vt olusturur | giris | RLS atlar | baglanti siniri'
SELECT rolname, rolsuper, rolinherit, rolcreaterole, rolcreatedb,
       rolcanlogin, rolbypassrls, rolconnlimit
FROM pg_roles
WHERE rolname !~ '^pg_'
ORDER BY 1;

\echo '## rol uyelikleri: rol | uye | yonetici | inherit | set'
SELECT pg_get_userbyid(m.roleid), pg_get_userbyid(m.member),
       m.admin_option, m.inherit_option, m.set_option
FROM pg_auth_members AS m
WHERE pg_get_userbyid(m.member) !~ '^pg_'
ORDER BY 1, 2;