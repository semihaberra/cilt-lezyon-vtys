# PostgreSQL ve pgvector Performans On Deneyleri

Hazirlayan: Nehir Mani
Tarih: 11.12.2026

## 1. Veri seti ve ortam

- Toplam goruntu: 43141
- Kopya goruntu: 436
- Aranabilir goruntu: 42705
- Toplam vektor: 86282
- Vektor boyutu: 512
- Modeller: CLIP ve BiomedCLIP
- PostgreSQL: 17
- pgvector: 0.8.7
- Docker bellek siniri: 3 GiB

## 2. HNSW arama parametreleri (DBR-78, DBR-80)

| Model | ef_search | Ortalama (ms) | Recall@10 |
|---|---:|---:|---:|
| CLIP | 16 | 65.28 | 0.980 |
| CLIP | 40 | 78.03 | 1.000 |
| CLIP | 64 | 67.53 | 1.000 |
| CLIP | 128 | 78.33 | 1.000 |
| CLIP | 256 | 134.40 | 1.000 |
| BiomedCLIP | 16 | 85.09 | 0.935 |
| BiomedCLIP | 40 | 94.21 | 0.960 |
| BiomedCLIP | 64 | 92.41 | 0.965 |
| BiomedCLIP | 128 | 89.08 | 1.000 |
| BiomedCLIP | 256 | 130.04 | 1.000 |

## 3. HNSW indeks yapisi (DBR-80)

CLIP, ef_search=64.

| m | ef_construction | Olusturma (sn) | Ortalama (ms) | Recall@10 |
|---:|---:|---:|---:|---:|
| 16 | 64 | 24.2183 | 4.2935 | 1.000 |
| 8 | 64 | 14.9760 | 3.7211 | 1.000 |
| 32 | 64 | 55.0738 | 6.1660 | 1.000 |
| 16 | 128 | 41.2006 | 4.9589 | 1.000 |
| 16 | 256 | 65.8884 | 5.0395 | 1.000 |

## 4. IVFFlat (DBR-79, DBR-81)

| lists | probes | Ortalama (ms) | Recall@10 | Indeks kullanimi |
|---:|---:|---:|---:|---:|
| 43 | 1 | 2.7984 | 0.595 | Evet |
| 43 | 5 | 8.9377 | 0.970 | Evet |
| 43 | 10 | 13.9151 | 0.995 | Evet |
| 43 | 20 | 23.4648 | 1.000 | Evet |
| 43 | 40 | 191.7839 | 1.000 | Hayir |
| 207 | 1 | 2.0636 | 0.445 | Evet |
| 207 | 5 | 3.2768 | 0.875 | Evet |
| 207 | 10 | 5.6648 | 0.955 | Evet |
| 207 | 20 | 7.5711 | 0.990 | Evet |
| 207 | 40 | 12.3504 | 0.995 | Evet |

43 lists ve 40 probes deneyinde planlayici
IVFFlat indeksini tercih etmemistir.

## 5. Halfvec (DBR-87)

| Tur | Tablo (MiB) | Indeks (MiB) | Toplam (MiB) | Recall@10 |
|---|---:|---:|---:|---:|
| vector | 116.5547 | 111.2188 | 227.7734 | 1.00 |
| halfvec | 48.0078 | 55.6328 | 103.6406 | 0.99 |

Toplam depolama tasarrufu: %54.5.
Asil veritabani vector(512) olarak korunmustur.

## 6. Yinelemeli indeks tarama (DBR-84)

| Filtre | Secicilik | Kapali recall | Acik recall |
|---|---:|---:|---:|
| Cinsiyet | %52.16 | 0.910 | 0.990 |
| Bolge | %6.82 | 0.155 | 0.995 |
| Birlesik | %0.85 | 1.000 | 1.000 |

Bolge filtresinde eksik sonuc orani %95'ten %0'a dusmustur.
Birlesik filtrede HNSW indeksi kullanilmamistir.

## 7. Bellek ayarlari (DBR-86)

### maintenance_work_mem

| Bellek | Ortalama olusturma (sn) |
|---|---:|
| 64 MB | 87.0583 |
| 128 MB | 25.1713 |
| 256 MB | 25.0620 |

### work_mem

| Bellek | Ortalama sorgu (ms) |
|---|---:|
| 4 MB | 4.9481 |
| 16 MB | 4.8282 |
| 64 MB | 5.1778 |

### shared_buffers

| Bellek | Olusturma (sn) | Ortalama sorgu (ms) | p95 (ms) |
|---|---:|---:|---:|
| 128 MB | 25.7507 | 3.6695 | 7.0951 |
| 256 MB | 25.9954 | 4.2109 | 6.3689 |
| 512 MB | 27.0587 | 3.1605 | 3.8068 |

Kalici PostgreSQL bellek ayarlari degistirilmemistir.

## 8. Iliskisel indeksler (DBR-82, DBR-83)

| Sorgu | Indekssiz (ms) | Tek sutunlu (ms) |
|---|---:|---:|
| Yas | 8.7482 | 2.8348 |
| Goruntu cinsiyeti | 8.9020 | 4.3059 |
| Hasta cinsiyeti | 0.4227 | 0.2487 |
| Bolge | 4.6240 | 0.3863 |
| Teshis | 4.2054 | 0.2580 |
| Bolge ve teshis | 5.3944 | 0.6726 |

Bolge ve teshis bilesik indeksli sorgu: 0.1149 ms.
Indekssiz sorguya gore yaklasik 46.95 kat hizlanma.

Goruntu cinsiyet indeksi 004_indeksler.sql dosyasina
eklenmistir (nehir/erd, dee2f4e).

## 9. Deney kosullari ve sinirlamalar

- Rastgele tohum: 42.
- Vektor deneylerinde 20 kaynak goruntu kullanilmistir.
- Ayni lezyon ve bilinen ayni hasta sonuclari dislanmistir.
- Kopyalar vektor aramalarina dahil edilmemistir.
- Recall@10 icin indekssiz tam arama referans alinmistir.
- HNSW arama genisligi deneyinde Python depo arayuzu olculmustur.
- Diger vektor deneylerinde dogrudan SQL sorgulari olculmustur.
- Bu iki gecikme olcumu dogrudan karsilastirilmamalidir.
- Iliskisel indeks deneylerinde her sorgu 20 kez olculmustur.
- Gecici deney tablolari ve ayri deney konteynerleri kullanilmistir.
- Asil vektor indeksleri korunmustur.
- Sonuclar on deney niteligindedir.
- Tam parametre taramasi ve ortak NumPy referansli
  PostgreSQL-Qdrant kiyaslamasi henuz tamamlanmamistir.

## 10. Sonuc dosyalari

Ham deney sonuclari ve ozet CSV dosyalari yerel veri/
klasorunde saklanmaktadir. Veri seti, vektorler ve
baglanti sifreleri GitHub deposuna eklenmemistir.

## 11. Deneylerin yeniden calistirilmasi

Komutlar depo ana klasorunde calistirilmalidir.
POSTGRES_DSN ortam degiskeni tanimlanmis ve guncel
veri seti PostgreSQL'e yuklenmis olmalidir.

    python -m veritabani.deneyler.hnsw_ef_search
    python -m veritabani.deneyler.hnsw_yapi
    python -m veritabani.deneyler.ivfflat
    python -m veritabani.deneyler.halfvec
    python -m veritabani.deneyler.iterative_scan
    python -m veritabani.deneyler.bellek
    python -m veritabani.deneyler.btree
    python -m veritabani.deneyler.shared_buffers

Shared_buffers deneyinde ayri konteynerler icin
1536 MiB bellek siniri kullanilmistir.

Deneyler yeniden calistirildiginda ilgili yerel CSV
sonuc dosyalari guncellenir.
