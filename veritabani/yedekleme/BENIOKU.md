# PostgreSQL yedekleme ve geri yükleme (FR-55)

## Ne yapar

`yedekle.sh` iki dosya üretir:
- `roller.sql`: `pg_dumpall --roles-only`. Roller tek bir veritabanına değil sunucuya aittir; `pg_dump` onları almaz.
- `veritabani.dump`: `pg_dump`, özel biçim (sıkıştırılmış).

Yedek almadan önce ve sonra veritabanının **parmak izini** (`parmak_izi.sql`) alır; yedek sırasında veritabanına yazılırsa iki parmak izi farklı çıkar ve yedek geçersiz sayılır. Son olarak dosyaların SHA-256 özetlerini yazar.

`geri_yukle.sh` sırasıyla:
1. SHA-256 özetlerini denetler (bozulma ya da değişiklik).
2. Hedef sunucuyu denetler: sürüm, pgvector, aynı adlı veritabanı **ve sunucunun temiz olması** (aşağıya bakın).
3. Rolleri yükler (veritabanından önce; nesne sahipleri bu rollere bağlıdır).
4. Veritabanını yedekteki adıyla, veritabanı düzeyindeki yetkileriyle ve özgün sahipleriyle yeniden kurar (`pg_restore --create`, `--no-owner` kullanılmaz).
5. Parmak izini yedek anındakiyle karşılaştırır; tek satır fark bile varsa başarısız sayar.

Parmak izi şunları kapsar: her tablonun satır sayısı ve içerik özeti, sütunlar, kısıtlar, indeksler, tetikleyiciler, RLS politikaları, fonksiyon sahipleri ve SECURITY DEFINER bilgisi, tablo/sütun/veritabanı yetkileri, roller ve rol üyelikleri. Tablo listesi katalogdan okunur; yeni tablolar betik değişmeden doğrulamaya katılır.

## Gereksinimler

- Docker ve `pgvector/pgvector:pg17` imajı
- bash (Windows'ta Git Bash)
- Komutlar proje kök klasöründen çalıştırılır.

## Kullanım

### Yedek alma

Varsayılan: konteyner `vtys-test`, veritabanı `vtys`, klasör `<proje>/veri/yedekler`.

```bash
bash veritabani/yedekleme/yedekle.sh [konteyner] [veritabani]
```

**Proje klasörünüz OneDrive, Dropbox ya da benzeri bir bulut eşitleme klasöründeyse** yedekler buluta yüklenir; `.gitignore` bunu engellemez. Eşitlenmeyen bir klasör verin:

```bash
YEDEK_KLASORU="$HOME/vtys_yedekler" bash veritabani/yedekleme/yedekle.sh
```

Klasör yolu bulut eşitleme klasörüne benziyorsa betik uyarı verir.

Her yedek `<klasör>/<veritabani>_<YYYYMMDD_HHMMSS>/` altına yazılır. Klasör tek adımda oluşturulur; aynı saniyede başlayan iki yedek ayrı klasörlere (`_2` ekiyle) yazılır.

### Geri yükleme

Geri yükleme **yalnızca bu iş için açılmış yeni bir konteynere** yapılır:

```bash
docker run -d --name vtys-geri-test -e POSTGRES_PASSWORD=test pgvector/pgvector:pg17
bash veritabani/yedekleme/geri_yukle.sh <yedek_klasoru> vtys-geri-test
```

Hedef sunucuda `postgres` dışında bir rol ya da sistem veritabanları dışında bir veritabanı varsa geri yükleme durur. Neden: rol dosyası sunucunun tamamına uygulanır; aynı adlı rolleri başka işler kullanıyorsa ayarları ve şifreleri değişebilir. Bu denetim bilinçli olarak kapatılabilir (önerilmez):

```bash
TEMIZ_SUNUCU_DENETIMI=kapali bash veritabani/yedekleme/geri_yukle.sh <yedek_klasoru> <konteyner>
```

## Test sonuçları

| Test | Ortam | Sonuç |
|---|---|---|
| Yedek alma (43.141 görüntü, 86.282 vektör) | Berra, 15.12.2026 | 38 sn, 206 MB |
| Rol ve veritabanı olmayan yeni sunucuya geri yükleme + doğrulama | Berra, 15.12.2026 | 19 sn; 16 tablo ve tüm yapı/yetki bölümleri birebir aynı |
| Aynı iş, ikinci ortamda | Nehir, 15.12.2026 | Yedek 34 sn, geri yükleme ve doğrulama 63 sn, 206 MB; 16 tablo eşleşti |
| Aynı veritabanına ikinci kez geri yükleme | Berra | Reddedildi, veritabanına dokunulmadı |
| Yedek dosyasına 1 bayt eklenmesi | Berra | SHA-256 denetiminde yakalandı, sunucuya bağlanılmadı |
| Temiz olmayan sunucuya geri yükleme | Berra | Reddedildi |
| Aynı anda iki yedek | Berra | Ayrı klasörlere yazıldı |

## Dikkat ve sınırlamalar

- **Yedekler kişisel sağlık verisi içerir.** Depoya, buluta, Drive'a ya da sohbete konmaz. `roller.sql` rollerin şifre özetlerini de içerir.
- Yedek, uygulama veritabanına yazmıyorken alınmalıdır.
- `mv_teshis_ozeti` içeriği karşılaştırılmaz: türetilmiş veridir, `pg_restore` geri yüklerken yeniden hesaplar.
- **Kısıt karşılaştırmasının sınırlaması:** `pg_dump` → `pg_restore` gidiş-dönüşünde PostgreSQL kısıt tanımlarındaki tip dönüşümlerinin yerini değiştirebilir (ör. `ANY ((ARRAY['a'::character varying])::text[])` → `ANY (ARRAY[('a'::character varying)::text])`; anlam aynı). Bu yüzden karşılaştırmada tip dönüşümleri ve **tüm parantezler** çıkarılır. Bunun bedeli: yalnızca parantezlerin yerine göre anlamı değişen iki ifade (ör. `(a OR b) AND c` ile `a OR (b AND c)`) aynı görünür. Kısıtlar yedekteki tanımdan yeniden kurulduğu ve verinin kısıtlara uyduğu tablo içerik özetleriyle ayrıca doğrulandığı için bu sınırlama kabul edilmiştir.
- Ölçüm sırasında HNSW vektör indeksi yoktu. İndeksler geri yüklemede yeniden kurulduğu için HNSW indeksli bir veritabanında geri yükleme daha uzun sürer.