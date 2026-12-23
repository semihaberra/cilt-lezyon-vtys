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

Compose'taki PostgreSQL `127.0.0.1:5433` portunu kullanır; aynı portu kullanan başka bir PostgreSQL (örneğin test için açılan `vtys-test`) ile birlikte çalıştırılamaz, birini durdur.

Sürümler sabittir, `latest` kullanılmaz (NFR-10, NFR-35).

### PostgreSQL şemasını kurma

Konteyner boş açılır. Şema, `veritabani/pgvector/` klasöründeki numaralı SQL dosyalarıyla kurulur. Dosyalar numara sırasıyla uygulanmalıdır (001'den başlayarak, klasördeki hepsi). Veritabanı adı `vtys`'dir, 006 numaralı betik bu adı kullanır.

```
docker exec vtys_postgres rm -rf /tmp/sql
docker cp veritabani/pgvector vtys_postgres:/tmp/sql
docker exec vtys_postgres sh -c 'for f in /tmp/sql/[0-9]*.sql; do echo $f; psql -U postgres -d vtys -v ON_ERROR_STOP=1 -q -f $f || exit 1; done'
```

İlk satır eski kopyayı siler: `/tmp/sql` zaten varsa `docker cp` dosyaları `/tmp/sql/pgvector/` altına koyar ve döngü eski kopyayı kurar.

Betikler hata verirse işlem durur. Mevcut verisi olan bir veritabanında kurulum betikleri kontrolsüz yeniden çalıştırılmamalıdır; verili ortamda yalnızca eksik yeni numaralı betik (örneğin yedek aldıktan sonra son eklenen dosya) uygulanır.

Giriş (LOGIN) rollerinin şifreleri SQL dosyalarında yoktur, her ortamda ayrıca belirlenir ve depoya eklenmez:

```
docker exec -it vtys_postgres psql -U postgres -d vtys -c "\password uygulama_giris"
```

Aynı komut `uygulama_kimlik_giris` ve `vtys_hata_giris` için de çalıştırılır (e-posta göndericisinin giriş hesabı için 012'ye bakın). Ayrıntılar: `veritabani/postgresql_kullanim_rehberi.md`.

### İlk vektör veritabanı tercihi (yalnızca ilk kurulum)

Sistemin aramada hangi vektör veritabanını kullanacağı (`pgvector` veya `qdrant`) `sistem_ayari` tablosunda tutulur; sonrasında yönetici ekranındaki seçim geçerlidir (FR-69). İlk kurulumda başlangıç değeri `.env` dosyasındaki `VEKTOR_VERITABANI_ILK_TERCIH` ile verilir. Değer boş ya da tanımsızsa `pgvector` kullanılır, `pgvector` ve `qdrant` dışındaki bir değer hata verir ve hiçbir şey yazılmaz.

Şema kurulduktan sonra bir kez çalıştırılır:

```
python -m veritabani.ilk_tercih_uygula
```

Araç, `vtys_postgres` konteynerinde `postgres` hesabıyla tek bir `UPDATE` yapar (uygulama rollerine ek yetki gerekmez; 016'daki `ON CONFLICT DO NOTHING` ve yetki yapısı aynen kalır). Uygulama bu değişkeni çalışırken okumaz, bu yüzden yeniden başlatma yöneticinin seçimini ezmez. Ek olarak yönetici ekranından en az bir kez seçim yapılmışsa (`denetim_kaydi`'nda `vektor_veritabani_degistirme` kaydı varsa) araç hiçbir şey değiştirmez. Bu `UPDATE` denetim kaydı yazmaz, çünkü kurulum anında oturum açmış bir kullanıcı yoktur. Konteyner adı farklıysa `.env`'ye `PG_KONTEYNER=<ad>` eklenir.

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
| `VEKTOR_VERITABANI_ILK_TERCIH` | yok | `pgvector` veya `qdrant`; yalnızca ilk kurulumda `ilk_tercih_uygula` okur, boşsa `pgvector`. |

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

Anlık görüntünün yanındaki `<ad>.snapshot.json` dosyası zorunludur (SHA-256 ve kayıt sayılarını içerir); yoksa ya da eksikse hiçbir şey yüklenmez. `vakalar` takma adının baktığı koleksiyonun üzerine `--uzerine-yaz` ile bile yazılmaz, yeni bir ad verilir (`--koleksiyon <ad>_yeni`). Takma ad, ancak kayıt sayıları anlık görüntüdekiyle tutarsa bağlanır.

Qdrant, vektör klasöründen (yeni koleksiyon kurar; klasörde `kimlikler.csv`, `vektorler_clip.npy`, `vektorler_biomedclip.npy` bulunmalı, üst veri `veri/ust_veri.parquet`'ten gelir):

```
python -m veritabani.qdrant.yukle veri/gercek vakalar_v5
```

Her vektör boyut, sonlu değer ve birim uzunluk açısından denetlenir, yüklemeden sonra örnek noktalar geri okunur. Takma ad yalnızca bu doğrulamalardan sonra çevrilir; hata olursa yeni koleksiyon, takma adın ona bakmadığı kesinse silinir. Aynı adlı bir koleksiyon varsa komut reddeder (`--uzerine-yaz` ile bilerek ezilir, takma adlı koleksiyon yine korunur).

Dışarıdan içe aktarılan yeni kayıtlar (FR-64, `veri/ice_aktarma/<zaman>_<dosya>/` klasörü: `kimlikler.csv`, `vektorler_clip.npy`, `vektorler_biomedclip.npy`, `kayitlar.json`) mevcut koleksiyona eklenir; yeni koleksiyon kurulmaz ve takma ad değişmez:

```
python -m veritabani.qdrant.yukle --ekle veri/ice_aktarma/<klasor> --kuru
python -m veritabani.qdrant.yukle --ekle veri/ice_aktarma/<klasor>
```

`--kuru` yalnızca denetler. Klasörde `hazir.txt` (PostgreSQL yazımı onaylandı) yoksa ya da `DOGRULANMADI.txt` varsa yüklenmez. Dosyalardaki i. satır/kayıt aynı görüntüdür; sıra, sayı, alan adları, vektör boyutu/normu denetlenir. Qdrant'ta işlem olmadığı için önce tüm kimlikler koleksiyonda aranır: biri bile varsa hiçbir şey yüklenmez. Yükleme yarıda kesilirse (hata ya da Ctrl+C) yalnızca bu yüklemede eklenen noktalar silinir. Başarılı olursa klasöre `qdrant_yuklendi.txt` yazılır ve aynı klasör aynı koleksiyona ikinci kez yüklenmez. Qdrant kimliği, ana yüklemeyle aynı `uuid5` kuralıyla üretilir; `genislik`/`yukseklik` yalnızca PostgreSQL'e gider, payload'a yazılmaz.

**Bilinen sınır.** Kimlik denetimi ile yazma arasında başka bir süreç aynı kimliği eklerse `upsert` onu ezer ve geri alma onu siler. Tek operatörlü kurulumda bu pencere bilerek kabul edilmiştir (018'deki gibi); yükleme sırasında aynı koleksiyona başka yükleme yapılmaz.

**Yarım kalan yükleme (tıkanan klasör).** Yükleme başlamadan hemen önce klasöre bir **yükleme kaydı** (`qdrant_yukleniyor.txt`: hedef koleksiyon, nokta sayısı, kimliklerin özeti) yazılır; yükleme başarıyla biterse ya da geri alma başarılı olursa silinir. Noktalar yüklenip doğrulandıktan sonra `qdrant_yuklendi.txt` yazılamazsa (örneğin klasörde yazma izni yoksa) kayıt **silinmez**, komut hata verir ve noktalar yerinde kalır; mesajdaki `--geri-al` komutuyla geri alınabilir ya da noktalar tutulacaksa `qdrant_yukleniyor.txt` elle silinir. Geri alma da başarısız olursa (bağlantı kopması gibi) ya da işlem aniden kesilirse noktalar ve kayıt kalır, `qdrant_yuklendi.txt` yazılmaz ve klasör "yarım kalmış yükleme kaydı var" diye reddedilir. Kurtarma:

```
python -m veritabani.qdrant.yukle --geri-al veri/ice_aktarma/<klasor>            # kaç nokta var, göster
python -m veritabani.qdrant.yukle --geri-al veri/ice_aktarma/<klasor> --onayla   # sil
```

`--geri-al` **yalnızca yükleme kaydı varsa** çalışır: hiç başlamamış bir yükleme için ya da kimlikler başka yoldan koleksiyona girmişse hiçbir şey silmez ("yükleme kaydı yok"). Kayıttaki koleksiyon adı ve kimlik özeti denetlenir (`--koleksiyon` verilirse kayıtla uyuşmalı, `kimlikler.csv` yükleme başladıktan sonra değişmişse silinmez) ve klasör o koleksiyona başarıyla yüklenmişse (`qdrant_yuklendi.txt`) de çalışmaz. Silme yalnızca klasörün kimliklerini kapsar; kayıt varken hiç nokta kalmamışsa komut yalnızca kaydı temizler.

**Tam yeniden kurulum.** `yukle veri/gercek vakalar_vN` yalnızca ana klasördeki görüntüleri yükler; daha önce içe aktarılmış klasörler yeni koleksiyonda olmaz. Takma ad yeni koleksiyona çevrildikten sonra bu klasörler `--ekle` ile yeniden eklenir (işaret dosyası yalnızca aynı koleksiyona ikinci yüklemeyi engeller; başka koleksiyon için bilgi mesajı yazar).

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
python testler/yukle_test.py
python testler/qdrant_ice_aktarma_test.py
python testler/ilk_tercih_test.py
```

Hepsi sahte ya da bellek içi Qdrant/psql ile çalışır, Docker ya da anahtar gerekmez. PostgreSQL testleri için `veritabani/postgresql_kullanim_rehberi.md` bölüm 11'e bakın.

### E-posta göndericisi ve yerel Mailpit (sunum ve test)

E-posta kuyruğu `python -m eposta.gonderici` ile gönderilir (`--kuru` yalnızca listeler, `--surekli` döngüde çalışır). Gerçek kullanımda Gmail SMTP'si (STARTTLS + uygulama şifresi) kullanılır. **Gerçek Gmail gönderimi geliştirme ortamında doğrulanamadı**: bağlantı ve TLS kuruluyor, oturum açma adımında sunucu bağlantıyı kapatıyor. Sunum ve testte e-postanın üretim yolunu (kuyruk, davet bağlantısı, iletinin içeriği) göstermek için gerçek e-posta yerine yerel **Mailpit** kullanılır; Mailpit iletileri hiçbir yere göndermez, yalnızca kendi arayüzünde gösterir.

1. Mailpit'i başlat. Portlar yalnızca bu bilgisayara açılır (`127.0.0.1`), ağdan erişilemez:

```
docker run -d --name vtys_mailpit -p 127.0.0.1:1025:1025 -p 127.0.0.1:8025:8025 axllent/mailpit
```

SMTP portu 1025, web arayüzü 8025'tir. Etiket verilmezse en son sürüm iner; sürüm sabitliği (NFR-10) için `docker image ls axllent/mailpit` ile inen sürümü öğrenip komutta `axllent/mailpit:<sürüm>` biçiminde kullan.

2. `.env` dosyasına şunları yaz (`SMTP_SIFRE` gerekmez, `SMTP_KULLANICI` yalnızca "Kimden" adresidir, herhangi bir adres olabilir):

```
SMTP_YEREL=1
SMTP_SUNUCU=127.0.0.1
SMTP_PORT=1025
SMTP_KULLANICI=bildirim@ornek.invalid
UYGULAMA_ADRESI=http://localhost:8501
```

3. Bekleyenleri listele, sonra gönder; iletileri http://127.0.0.1:8025 adresinde gör:

```
python -m eposta.gonderici --kuru
python -m eposta.gonderici
```

Kurallar:

- `SMTP_YEREL=1` yalnızca `SMTP_SUNUCU` `localhost` ya da `127.0.0.1` iken geçerlidir. Başka bir sunucuyla (örneğin `smtp.gmail.com`, ya da `SMTP_SUNUCU` hiç verilmeden) kullanılırsa gönderici hata verip çalışmayı reddeder. Bu modda TLS ve oturum açma yapılmaz.
- `SMTP_YEREL` ayarsız ya da `0` ise hiçbir şey değişmez: Gmail yolu eskisi gibi STARTTLS (sertifika doğrulamalı) ve oturum açmayla çalışır. `0` ve `1` dışındaki değer hata verir.
- Yalnızca **sentetik** hasta ve hekim verisiyle dene (örneğin `@ornek.invalid` adresleri); gerçek kişi bilgisi kullanma. Davet iletileri tek kullanımlık anahtar içerir, işin bitince test kayıtlarını sil.
- Bitince: `docker rm -f vtys_mailpit` (iletiler konteynerle birlikte gider) ve `.env`'deki `SMTP_YEREL` satırını kaldır ya da `0` yap.

Birim testleri (`python -m pytest testler/eposta_gonderici_test.py -v`) yerel moddaki ayar denetimlerini ve `starttls`/`login` çağrılarının yalnızca Gmail yolunda yapıldığını sahte SMTP ile sınar; veritabanı testleri `.env`'de DSN yoksa atlanır.

### Durdurma

- Durdur (veri kalır): `docker compose -f docker/docker-compose.yml --env-file .env down`
- Verileri de sil: komutun sonuna `-v` ekle.

### Notlar

- `.env` dosyası depoya girmez, yalnızca `.env.example` girer.
- Qdrant ve PostgreSQL şifreleri `.env` dosyasında tutulur.
