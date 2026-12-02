# cilt-lezyon-vtys

## Docker ortamı (PostgreSQL + pgvector ve Qdrant)



Gereksinim: Docker Desktop kurulu ve açık olmalı (sol altta "Engine running").



### Kurulum



1. Depoyu klonla ve proje klasörüne gir.

2. `.env.example` dosyasını `.env` adıyla kopyala ve şifreleri yaz:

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



### Bağlantı testi



```

pip install qdrant-client python-dotenv

python testler/qdrant_baglanti.py

```



Çıktıda `collections=[]` görünmesi bağlantının çalıştığını gösterir.



### Durdurma



- Durdur (veri kalır): `docker compose -f docker/docker-compose.yml --env-file .env down`

- Verileri de sil: komutun sonuna `-v` ekle.



### Notlar



- `.env` dosyası depoya girmez, yalnızca `.env.example` girer.

- Qdrant ve PostgreSQL şifreleri `.env` dosyasında tutulur.

