# cilt-lezyon-vtys

Cilt lezyonu benzer vaka arama sistemi (VTYS dönem projesi, Şube A Grup 5).

## Docker ortamı (PostgreSQL + pgvector ve Qdrant)

Gereksinim: Docker Desktop kurulu ve açık olmalı (sol altta "Engine running").

### Kurulum

1. Depoyu klonla ve proje klasörüne gir.
2. `.env.example` dosyasını `.env` adıyla kopyala ve değerleri yaz:
   - Windows PowerShell: `copy .env.example .env`
   - Mac/Linux: `cp .env.example .env`
3. Ortamı başlat (proje ana klasöründen):

```
docker compose -f docker/docker-compose.yml --env-file .env up -d
```

4. Kontrol et:
   - `docker ps` komutunda iki konteyner `Up` görünmeli.
   - Qdrant paneli: http://localhost:6333/dashboard

### Sürümler ve portlar

| Servis | İmaj | Port | Kaynak sınırı |
|---|---|---|---|
| PostgreSQL + pgvector | pgvector/pgvector:pg17 | 5433 | 4 CPU, 6 GB |
| Qdrant | qdrant/qdrant:v1.19.2 | 6333 | 4 CPU, 6 GB |

Kıyaslama testleri iki sistem için aynı Docker sınırlarıyla çalıştırılır (NFR-33) ve ölçüm sırasında diğer konteyner durdurulur. Geliştirme bilgisayarında Docker Desktop'ın kullanılabilir belleği 7,4 GiB olduğundan NFR-33'teki 8 GB örneği uygulanamadı, iki sisteme de eşit 6 GB verildi. Sınır değişirse kıyaslama raporuna yazılır.

Sürümler sabittir, `latest` kullanılmaz (NFR-10, NFR-35).

### PostgreSQL şemasını kurma

Konteyner boş açılır. Şema, `veritabani/pgvector/` klasöründeki numaralı SQL dosyalarıyla kurulur. Dosyalar numara sırasıyla uygulanmalıdır (001'den başlayarak, klasördeki hepsi). Veritabanı adı `vtys`'dir, 006 numaralı betik bu adı kullanır.

```
docker cp veritabani/pgvector vtys_postgres:/tmp/sql
docker exec vtys_postgres sh -c 'for f in /tmp/sql/[0-9]*.sql; do echo $f; psql -U postgres -d vtys -v ON_ERROR_STOP=1 -q -f $f || exit 1; done'
```

Betikler hata verirse işlem durur. Mevcut verisi olan bir veritabanında kurulum betikleri kontrolsüz yeniden çalıştırılmamalıdır; verili ortamda yalnızca eksik yeni numaralı betik (örneğin yedek aldıktan sonra son eklenen dosya) uygulanır.

Giriş (LOGIN) rollerinin şifreleri SQL dosyalarında yoktur, her ortamda ayrıca belirlenir ve depoya eklenmez:

```
docker exec -it vtys_postgres psql -U postgres -d vtys -c "\password uygulama_giris"
```

Aynı komut `uygulama_kimlik_giris` ve `vtys_hata_giris` için de çalıştırılır (e-posta göndericisinin giriş hesabı için 012'ye bakın). Ayrıntılar: `veritabani/postgresql_kullanim_rehberi.md`.

### Bağlantı değişkenleri (`.env`)

| Değişken | Hesap | Kullanım |
|---|---|---|
| `POSTGRES_DSN` | yönetim hesabı | Veri yükleme, indeks, bakım, `sorgu_tutarliligi`. RLS'i atlayabilen bir hesap gerekir. Normal uygulama oturumunda kullanılmaz. |
| `POSTGRES_UYGULAMA_DSN` | `uygulama_giris` | Sınırlı yetkili uygulama bağlantısı. |
| `POSTGRES_KIMLIK_DSN` | `uygulama_kimlik_giris` | Oturum öncesi giriş ve davet kabulü. |
| `POSTGRES_HATA_DSN` | `vtys_hata_giris` | Bağımsız hata kaydı. |
| `POSTGRES_GONDERICI_DSN` | gönderici hesabı | E-posta göndericisi. |
| `QDRANT_ANAHTAR` | Qdrant yazma anahtarı | Yükleme, anlık görüntü, sorgu kaydı. |
| `QDRANT_OKUMA_ANAHTARI` | Qdrant okuma anahtarı | Arama (`QdrantDeposu(..., salt_okuma=True)`). |

Örnek biçim: `postgresql://uygulama_giris:SIFRE@127.0.0.1:5433/vtys?connect_timeout=5`

Gerçek şifreler ve DSN değerleri depoya eklenmez.

### Verileri yükleme

PostgreSQL (depo ana klasöründen):

```
python -m veritabani.veri_yukle --help
python -m veritabani.veri_yukle --veri veri
python -m veritabani.veri_yukle --veri veri --uygula
```

İlk komut seçenekleri, ikincisi ön kontrolü, üçüncüsü gerçek yüklemeyi yapar. Yüklemeden sonra vektör indeksleri (yönetim bağlantısıyla):

```
SELECT vektor_indeksi_olustur('clip', 'hnsw', 16, 64);
SELECT vektor_indeksi_olustur('biomedclip', 'hnsw', 16, 64);
```

Qdrant, hazır bir anlık görüntüden (snapshot):

```
python -m veritabani.qdrant.anlik_goruntu yukle veri/yedek/<ad>.snapshot
```

Hedef koleksiyon zaten varsa komut reddeder; bilerek üzerine yazmak için `--uzerine-yaz` eklenir. `vakalar` takma adı yalnızca kayıt sayıları anlık görüntüdekiyle tutarsa bağlanır.

### Bağlantı testi

```
pip install -r requirements.txt
python testler/qdrant_baglanti.py
```

Çıktıda `collections=[]` görünmesi (boş Qdrant'ta) bağlantının çalıştığını gösterir.

### Testler

```
python testler/qdrant_depo_test.py
python testler/anlik_goruntu_test.py
```

İkisi de sahte Qdrant ile çalışır, Docker ya da anahtar gerekmez. PostgreSQL testleri için `veritabani/postgresql_kullanim_rehberi.md` bölüm 11'e bakın.

### Durdurma

- Durdur (veri kalır): `docker compose -f docker/docker-compose.yml --env-file .env down`
- Verileri de sil: komutun sonuna `-v` ekle.

### Notlar

- `.env` dosyası depoya girmez, yalnızca `.env.example` girer.
- Qdrant ve PostgreSQL şifreleri `.env` dosyasında tutulur.
