# PostgreSQL yedekleme ve geri yükleme (FR-55)

## Ne yapar

`yedekle.sh` iki dosya üretir:
- `roller.sql`: `pg_dumpall --roles-only`. Roller tek bir veritabanına değil sunucuya aittir; `pg_dump` onları almaz.
- `veritabani.dump`: `pg_dump`, özel biçim (sıkıştırılmış).

Yedek almadan önce ve sonra veritabanının **parmak izini** (`parmak_izi.sql`) alır. Yedek sırasında veritabanına yazılırsa iki parmak izi farklı çıkar ve yedek geçersiz sayılır. Son olarak dosyaların SHA-256 özetlerini yazar.

`geri_yukle.sh` sırasıyla:
1. SHA-256 özetlerini denetler (bozulma ya da değişiklik).
2. Hedef sunucuyu denetler. Aynı adda veritabanı varsa **durur, üzerine yazmaz**.
3. Rolleri yükler (veritabanından önce, çünkü nesne sahipleri bu rollere bağlıdır).
4. Veritabanını yedekteki adıyla, veritabanı düzeyindeki yetkileriyle ve özgün sahipleriyle yeniden kurar (`pg_restore --create`, `--no-owner` kullanılmaz).
5. Parmak izini yedek anındakiyle karşılaştırır. Tek satır fark bile varsa başarısız sayar.

Parmak izi şunları kapsar: her tablonun satır sayısı ve içerik özeti, sütunlar, kısıtlar, indeksler, tetikleyiciler, RLS politikaları, fonksiyon sahipleri ve SECURITY DEFINER bilgisi, tablo/sütun/veritabanı yetkileri, roller ve rol üyelikleri. Tablo listesi katalogdan okunur; yeni tablolar betik değişmeden doğrulamaya katılır.

## Gereksinimler

- Docker ve `pgvector/pgvector:pg17` imajı
- bash (Windows'ta Git Bash)
- Komutlar proje kök klasöründen çalıştırılır.

## Kullanım

Yedek alma (varsayılan: konteyner `vtys-test`, veritabanı `vtys`):

```bash
bash veritabani/yedekleme/yedekle.sh [konteyner] [veritabani]
```

Yedek `veri/yedekler/<veritabani>_<YYYYMMDD_HHMMSS>/` altına yazılır.

Yepyeni bir sunucuya geri yükleme:

```bash
docker run -d --name vtys-geri-test -e POSTGRES_PASSWORD=test pgvector/pgvector:pg17
bash veritabani/yedekleme/geri_yukle.sh veri/yedekler/<klasor> vtys-geri-test
```

## Test sonuçları (15 Aralık 2026)

| Test | Sonuç |
|---|---|
| Yedek alma (43.141 görüntü, 86.282 vektör) | 38 sn, 206 MB |
| Rol ve veritabanı olmayan yeni sunucuya geri yükleme + doğrulama | 19 sn, 16 tablo ve tüm yapı/yetki bölümleri birebir aynı |
| Aynı veritabanına ikinci kez geri yükleme | Reddedildi, veritabanına dokunulmadı |
| Yedek dosyasına 1 bayt eklenmesi | SHA-256 denetiminde yakalandı, sunucuya bağlanılmadı |

## Dikkat

- **Yedekler kişisel sağlık verisi içerir.** `veri/` klasörü `.gitignore`'dadır; yedekler depoya, Drive'a ya da sohbete konmaz.
- `roller.sql` rollerin şifre özetlerini içerir.
- Yedek, uygulama veritabanına yazmıyorken alınmalıdır.
- `mv_teshis_ozeti` içeriği karşılaştırılmaz: türetilmiş veridir, `pg_restore` geri yüklerken yeniden hesaplar.
- Kısıt tanımları karşılaştırılırken tip dönüşümleri ve parantezler çıkarılır. `pg_dump` → `pg_restore` gidiş-dönüşünde PostgreSQL bunların yerini değiştirebilir; anlam aynı kalır.
- Ölçüm sırasında HNSW vektör indeksi yoktu. İndeksler geri yüklemede yeniden kurulduğu için, HNSW indeksli bir veritabanında geri yükleme daha uzun sürer.