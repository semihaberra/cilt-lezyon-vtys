# PostgreSQL Gereksinim ve Dosya Eslestirmesi

Hazirlayan: Nehir Mani
Guncelleme: 11 Aralik 2026

Durumlar:
- Hazir: Uygulanmis ve ilgili kontroller yapilmis.
- Kismi: Kod veya on deney hazir, son entegrasyon bekliyor.
- Bekliyor: Gereksinim henuz tamamlanmamis.

## 1. Sema ve veri butunlugu

| Gereksinim | Dosya | Durum |
|---|---|---|
| DBR-01 - DBR-16 Varliklar | 002_tablolar.sql, ER diyagrami | Hazir |
| DBR-45 Ust veri dogrulama | ortak_veri_kontrol.py | Hazir |
| FR-49 Ust veri kontrolu | ortak_veri_kontrol.py | Hazir |
| NFR-05 Veri butunlugu | 002_tablolar.sql, 003_kisitlar.sql | Hazir |
| NFR-21 Surumlu sema | Numarali SQL betikleri | Hazir |
| FR-08 Sorgu ve sonuc kaydi | sorgu_kayit.py | Hazir; RRF kismi |
| FR-11 Toplu yukleme | veri_yukle.py, pgvector_depo.py | Hazir |
| NFR-14 Toplu yukleme islemi | veri_yukle.py, pgvector_depo.py | Hazir |

## 2. Raporlama ve guvenlik

| Gereksinim | Dosya | Durum |
|---|---|---|
| FR-41 - FR-45 Raporlar | 005_gorunumler.sql | Hazir |
| DBR-74 Hasta gorunumu | 005_gorunumler.sql | Hazir |
| DBR-75 RLS | 006_guvenlik.sql | Hazir |
| DBR-76 JSON raporlari | 005_gorunumler.sql | Hazir |
| DBR-77 Denetim raporu | 005_gorunumler.sql | Hazir |
| NFR-12 Rapor performansi | raporlar_test.py, rapor_test_sonuclari.md | Test edildi |
| Sinirli uygulama oturumu | oturum.py, oturumlu_pgvector_depo.py | Hazir |
| Davet ve kullanici destegi | 007_davet_kullanici.sql | Hazir |
| Paylasim fonksiyonlari | 008_paylasim_fonksiyonlari.sql | Hazir |

## 3. Vektor veritabani islemleri

| Gereksinim | Islem | Dosya | Durum |
|---|---|---|---|
| DBR-90 | Benzer vaka aramasi | pgvector_depo.py | Hazir |
| DBR-91 | Filtreli arama | pgvector_depo.py | Hazir |
| DBR-92 | Lezyon ve hasta dislama | pgvector_depo.py | Hazir |
| DBR-93 | Gruplu arama | pgvector_depo.py | Hazir |
| DBR-94 | Benzerlik esigi | pgvector_depo.py | Hazir |
| DBR-95 | Teshis dagilimi | 005_gorunumler.sql | Hazir |
| DBR-96 | Model secimi ve RRF | pgvector_depo.py, rrf_arama.py, rrf_kayit.py | Kismi |
| DBR-97 | Geri bildirimle arama | oneri_arama.py | Hazir |
| DBR-98 | Metinle arama | metin_arama.py | Kismi |
| DBR-99 | Kopya tespiti | kopya_tespiti.py | Hazir |
| DBR-100 | COPY ile toplu yukleme | veri_yukle.py, pgvector_depo.py | Hazir |
| DBR-101 | Guncelleme ve silme | pgvector_islemler.py, indeks_bakimi.py | Hazir |
| DBR-102 | Halfvec | halfvec.py, 010_vektor_indeksleri.sql | Hazir |
| DBR-103 | Vektor boyutu | 002_tablolar.sql | Hazir |
| DBR-104 | Yedekleme ve geri yukleme | Semiha ile ortak calisma | Kismi |
| DBR-105 | Hata yonetimi | hata_yonetimi.py | Hazir |
| DBR-106 | Yeniden deneme | pgvector_guvenli_depo.py | Hazir |
| DBR-107 | EXPLAIN ANALYZE | sorgu_plani_incelemeleri.md | Hazir |

## 4. Indeks ve performans gereksinimleri

| Gereksinim | Dosya | Durum |
|---|---|---|
| DBR-78 HNSW | 010_vektor_indeksleri.sql | Hazir |
| DBR-79 IVFFlat | 010_vektor_indeksleri.sql, ivfflat.py | Hazir |
| DBR-80 HNSW parametreleri | hnsw_yapi.py, hnsw_ef_search.py | On deney |
| DBR-81 IVFFlat parametreleri | ivfflat.py | On deney |
| DBR-82 Iliskisel indeksler | 004_indeksler.sql, btree.py | Hazir |
| DBR-83 Bilesik indeksler | 004_indeksler.sql, btree.py | Hazir |
| DBR-84 Yinelemeli tarama | iterative_scan.py | On deney |
| DBR-85 Sorgu plani | sorgu_plani_incelemeleri.md | Hazir |
| DBR-86 Bellek ayarlari | bellek.py, shared_buffers.py | On deney |
| DBR-87 Halfvec | halfvec.py | On deney |
| DBR-88 Indeks bakimi | indeks_bakimi.py | Hazir |
| DBR-89 Deney sonuclarinin saklanmasi | indeks_testi tablosu | Bekliyor |

60 on deney senaryosunun aktarim dosyasi hazirdir.
Olculmeyen performans alanlari icin sahte deger
uretilmemistir.

## 5. Test kanitlari

- kurulum_test_sonuclari.md
- hata_entegrasyon_sonuclari.md
- rapor_test_sonuclari.md
- performans_on_deneyleri.md
- sorgu_plani_incelemeleri.md

Birlesik kurulum: 11 SQL betigi, 16 tablo.
Veri butunlugu: 20 yabanci anahtar, 0 yetim kayit.
Vektorler: 86282 kayit, tumu 512 boyutlu.
Hata yonetimi: 53 basarili kontrol.

## 6. Ekip bagimliliklari

Sevval:
- Ortak VakaDeposu sozlesmesi
- RRF kayit yapisi
- IndeksTesti kayit bicimi
- PostgreSQL-Qdrant kiyaslamasi

Semiha:
- Ust veri ve vektor dosyalari
- Gercek CLIP metin kodlayicisi
- Yedekleme ve geri yukleme

Dilara:
- Arama ekranlari
- Rapor ekranlari
- Kullanici ve paylasim islemleri
- Uctan uca arayuz entegrasyonu

Bu belge teknik uygulama durumunu gosterir.
Tum FR, NFR ve DBR gereksinimlerinin eksiksiz
karsilandigina dair nihai kabul belgesi degildir.

## 7. Paylasim ve model karsilastirma entegrasyonu

| Gereksinim | Durum |
|---|---|
| DBR-47 Paylasim kontrolleri | SQL altyapisi hazir |
| FR-57 Paylasim olusturma | SQL altyapisi hazir |
| FR-58 Hasta daveti | Davet kaydi ve e-posta kuyrugu hazir; e-posta entegrasyonu bekliyor |
| FR-59 Hasta ozeti | SQL fonksiyonu hazir |
| FR-62 Paylasimi geri alma | RLS kontrollu SQL guncellemesi test edildi |
| FR-63 E-posta bildirimi | Veritabani tetikleyicisi hazir |
| FR-67 Denetim kaydi | Olusturma hazir; goruntuleme ve geri alma bekliyor |
| NFR-28 Hasta veri gizliligi | SQL listeleme testleri basarili |

Yeni fonksiyonlar:
- public.hekim_paylasimlari()
- public.hasta_paylasimlari()

Kaynak:
nehir/erd, commit 984adcf,
008_paylasim_fonksiyonlari.sql

18 islev ve guvenlik testi basarilidir.
Gercek arayuz entegrasyonu Dilara ile yapilacaktir.

### FR-46 ve FR-47 model karsilastirma testi

Sorumlu: Dilara
PostgreSQL test destegi: Nehir

Kaynak dal: dilara/model-karsilastirma
Test edilen commit: 9bb5d6f
Dosya: veritabani/analiz/model_karsilastirma.sql

- Sorgu goruntusu: 488
- Bilinen teshis sinifi: 13
- Sonuc satiri: 14
- Calisma suresi: 153.68 saniye
- Bilinmeyen teshis kodu: unknown
- Bilinmeyen teshisli lezyon sayisi: 26706
- ANN indeksi kullanilmamistir.
- Test salt okunur transaction ile yapilmistir.

| Olcut | CLIP (%) | BiomedCLIP (%) |
|---|---:|---:|
| Ilk 1 | 29.7 | 38.1 |
| Ilk 5 | 27.3 | 31.9 |
| Ilk 10 | 25.1 | 29.3 |

Sonuclar teshis eslesme oranlaridir;
klinik teshis dogrulugu olarak yorumlanmamalidir.

Genel sonuc secilen orneklem icindir.
Az sayida lezyonu olan siniflar ve aday
dislama kurallari yorumlamada dikkate alinmalidir.
Iki modelin orneklem sayilarinin esitligi
ayrica dogrulanmamistir.

Yerel sonuc dosyalari:
- veri/model_karsilastirma_sonuclari.csv
- veri/model_karsilastirma_plan.json

Bu dosyalar GitHub deposuna eklenmemistir.
