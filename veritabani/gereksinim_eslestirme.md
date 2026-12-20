# PostgreSQL Gereksinim ve Dosya Eslestirmesi

Hazirlayan: Nehir Mani
Guncelleme: 20 Aralik 2026

Durumlar:
- Hazir: Uygulanmis ve ilgili kontroller yapilmis.
- Kismi: Kod veya on deney hazir, son entegrasyon bekliyor.
- Bekliyor: Gereksinim henuz tamamlanmamis.

## 1. Sema ve veri butunlugu

| Gereksinim | Dosya | Durum |
|---|---|---|
| DBR-01 - DBR-16 Varliklar | 002_tablolar.sql, 014-016 SQL, ER diyagrami | ERD guncellendi; nehir/erd-final, c4c6b35 |
| DBR-45 Ust veri dogrulama | veri-dogrulama/ortak_veri_kontrol.py | 43141 goruntu dogrulandi |
| FR-49 Ust veri kontrolu | veri-dogrulama/ortak_veri_kontrol.py | 436 kopyalik ortak listeyle dogrulandi |
| NFR-05 Veri butunlugu | 002_tablolar.sql, 003_kisitlar.sql | Hazir |
| NFR-21 Surumlu sema | Numarali SQL betikleri | Hazir |
| FR-08 Sorgu ve sonuc kaydi | sorgu_kayit.py, rrf_kayit.py | SQL ve entegrasyon testleri basarili |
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
| DBR-96 | Model secimi ve RRF | pgvector_depo.py, rrf_arama.py, rrf_kayit.py | Ortak RRF testleri basarili |
| DBR-97 | Geri bildirimle arama | oneri_arama.py | Hazir |
| DBR-98 | Metinle arama | metin_arama.py | Gercek CLIP testi basarili; arayuz kabul testi bekliyor |
| DBR-99 | Kopya tespiti | kopya_tespiti.py | Tam tarama basarili; 34 aday cift |
| DBR-100 | COPY ile toplu yukleme | veri_yukle.py, pgvector_depo.py | Hazir |
| DBR-101 | Guncelleme ve silme | pgvector_islemler.py, indeks_bakimi.py | Hazir |
| DBR-102 | Halfvec | halfvec.py, 010_vektor_indeksleri.sql | Hazir |
| DBR-103 | Vektor boyutu | 002_tablolar.sql | Hazir |
| DBR-104 | Yedekleme ve geri yukleme | Semiha ile ortak calisma | Izole geri yukleme testi basarili; nihai entegrasyon bekliyor |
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
| DBR-89 Deney sonuclarinin saklanmasi | 013_indeks_testi_bellek.sql, indeks_testi tablosu | 102 sonuc aktarildi |

60 on deney senaryosunun aktarim dosyasi hazirdir.
Olculmeyen performans alanlari icin sahte deger
uretilmemistir.

## 5. Test kanitlari

- kurulum_test_sonuclari.md
- hata_entegrasyon_sonuclari.md
- rapor_test_sonuclari.md
- performans_on_deneyleri.md
- sorgu_plani_incelemeleri.md

Birlesik kurulum: 19 SQL betigi, 17 tablo; 121/121 SQL davranis testi basarili.
Veri butunlugu: 20 yabanci anahtar, 0 yetim kayit.
Vektorler: 86282 kayit, tumu 512 boyutlu.
Hata yonetimi: onceki 53 kontrol ve guncel Qdrant entegrasyon testleri basarili.

## 6. Ekip bagimliliklari

Sevval:
- Ortak VakaDeposu sozlesmesi
- RRF kayit yapisi
- IndeksTesti kayit bicimi
- PostgreSQL-Qdrant kiyaslamasi

Semiha:
- Ust veri ve vektor dosyalari
- Gercek CLIP metin kodlayicisi (Semiha tarafindan test edildi)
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
| FR-67 Denetim kaydi | Davetli hasta hesabi dahil olusturma, goruntuleme, geri alma ve hesap islemleri SQL destegi test edildi |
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

## 8. Son gelistirmeler - 15 Aralik 2026

| Gereksinim | Dosya | Durum |
|---|---|---|
| FR-14, FR-19 | 007_davet_kullanici.sql | Yonetici hesap fonksiyonlari hazir |
| FR-15 | 015_kullanici_hesap_fonksiyonlari.sql | Giris SQL altyapisi test edildi |
| FR-17 | 015_kullanici_hesap_fonksiyonlari.sql | Sifre degistirme test edildi |
| FR-67 | 007, 008, 012, 015, 016, 017 SQL | Denetim kayitlari test edildi |
| FR-68 | 015_kullanici_hesap_fonksiyonlari.sql | Silme talebi test edildi; talebin islenmesi bekliyor |
| NFR-30 | 015_kullanici_hesap_fonksiyonlari.sql | KVKK onay kaydi ve RLS erisim kontrolu test edildi (14/14) |
| FR-69 | 016_sistem_ayarlari.sql | Sistem ayari test edildi |
| NFR-32 | depo.py, pgvector_depo.py | Ortak arayuz hazir |
| DBR-96 | rrf_arama.py, rrf_kayit.py | Ortak RRF kaydi ve gecmis testleri basarili |
| DBR-110 | sorgu_gecmisi.py, 014 SQL | Iki vektorle RRF gecmisi test edildi |
| DBR-115 | sorgu_tutarliligi.py | Sorgu kimlikleri kontrolu test edildi |
| FR-66, DBR-105, DBR-106 | qdrant_hata_entegrasyonu.py | Guncel callback testleri basarili |

FR-69 ile sistem_ayari tablosu eklenmistir.
Orijinal 16 varliga ek olarak semada 17 tablo bulunur.

014-016 betiklerinin kalici uygulamasi 16 Aralik 2026 tarihinde tamamlanmistir.
ER diyagrami c4c6b35 commit'i ile guncellenmistir.

IndeksTesti tablosuna 102 holdout deney sonucu aktarilmistir.
50 PostgreSQL ve 52 Qdrant sonucu bulunur.
Olculmeyen PostgreSQL bellek degerleri NULL olarak tutulur.

Ortak RRF, arayuz ve sorgu gecmisi icin kullanilir.
Qdrant yerlesik RRF, ayri hizli arama yontemidir.
Yerlesik RRF puani kosinus benzerligi olarak kaydedilmez.

FR-69: Ilk kurulum tercihi PR #5 ile tamamlandi.
VEKTOR_VERITABANI_ILK_TERCIH degiskeni ve
ilk_tercih_uygula.py betigi kullanilir.
016 yetki yapisi korunur.
Arayuz entegrasyonu ve ortak kabul testi ayrica dogrulanacaktir.

FR-64: Semiha sorumlulugunda. PostgreSQL dosya yolu benzersizligi icin 019 migration betigi Nehir tarafindan hazirlandi.
FR-72: Sevval ve Dilara ile ortak entegrasyon.

Gercek CLIP testi Semiha tarafindan tamamlandi.
Google OAuth, e-posta, yedekleme ve Streamlit icin
ekip entegrasyonu ve ortak kabul sonuclari ayri degerlendirilir.


## 9. Nihai teknik durum - 16 Aralik 2026

- 001-017 SQL semasi yerel PostgreSQL ortaminda hazirdir.
- 17 tablo ve 20 yabanci anahtar bulunur.
- 43141 goruntu, 436 kopya ve 86282 vektor korunmustur.
- Onceki kurulumda 105 SQL, 46 Python ve 7 gercek baglanti kontrolu basarilidir (158/158).
- 17 Aralik 2026 tarihli 001-018 birlesik kurulumunda 116/116 SQL testi basarilidir.
- 18 Aralik 2026 tarihli 001-019 birlesik kurulumunda 121/121 SQL testi basarilidir.
- 102 holdout deney sonucu IndeksTesti tablosuna aktarilmistir.
- CLIP tam kopya taramasinda 34 aday cift bulunmustur.
- Tarama suresi 29.666 saniyedir.
- Kopya adaylari mevcut veri kayitlarini degistirmemistir.
- Nihai ERD: nehir/erd-final, c4c6b35.

Kopya taramasi kaniti: kopya_tarama_sonuclari.md

Ortak kabul testleri, PR birlestirmeleri ve ekip
entegrasyonu ayri olarak tamamlanacaktir.


## Son entegrasyon - 17 Aralik 2026

- FR-49 dogrulama betigi ortak kopyalar.csv listesine uyarlanmistir.
- 43141 goruntu, 436 kopya ve 42705 kopya olmayan goruntu dogrulanmistir.
- 10 kaynak metadata hatasi ve 1008 uyari raporlanmistir.
- Dokuz kopya ciftinde lezyon kimligi farki, bunlardan birinde anatomik bolge farki bulunur.
- Kaynak metadata degistirilmemis, kopyalar arama ve degerlendirme disinda tutulmustur.
- Ayni lezyona ait hasta, teshis ve anatomik bolge celiskisi bulunmamistir.
- FR-67 icin 017_davetli_hasta_denetimi.sql eklenmistir.
- Yeni davetli hasta hesabi icin ayri kullanici_olusturma denetim kaydi yazilir.
- Mevcut hastayla tekrar paylasimda hesap denetimi tekrarlanmaz.
- Denetim hatasinda hesap, paylasim ve e-posta kuyrugu geri alinir.
- 008 testleri KVKK kosuluna uyarlanmistir.
- 015 testi veritabani/testler/ klasorune tasinmistir.
- PR #26 ile 012 testi kimlik rolune uyarlanmistir.
- Birlesik kurulum testi artik yerel SQL dosyalarini kullanir.
- 109/109 SQL davranis testi basarilidir.
- 017 kalici veritabanina uygulanmis, goruntu ve vektor sayilari korunmustur.

Bu sonuclar PostgreSQL altyapisini kapsar.
Ekipce yapilacak arayuz, e-posta ve Qdrant kabul testleri ayri degerlendirilir.


### 018 dahil birlesik kurulum dogrulamasi

- 001-018 migration betikleri izole ortamda basariyla kuruldu.
- 018 e-posta gonderim kosullari testi: 7/7.
- 001-018 kurulumunun toplami: 116/116 SQL testi.
- Onceki 109/109 sonucu, 001-017 kurulumuna aittir.
- Gercek veritabaninda 018'in kalici uygulamasi bu testle dogrulanmamistir.

### 019 dahil birlesik kurulum dogrulamasi (18 Aralik 2026)

- FR-64: goruntu.dosya_yolu icin uq_goruntu_dosya_yolu UNIQUE kisiti.
- Mevcut 43141 goruntu kaydinin dosya yollari benzersizdir.
- 001-019 migration betikleri izole ortamda basariyla kuruldu.
- 019 SQL regresyon testi: 5/5.
- Birlesik SQL regresyon testi: 121/121.
- PgvectorDeposu regresyon testi: 13/13.
- Otomatik veri yukleme regresyon testi: 9/9.
- PR #27 (87a2c00) ile depo seviyesinde ortak test: 6/6.
- ER diyagraminda dosya yolu UNIQUE kisiti modellendi.
- Gercek veritabanina 019'un kalici uygulamasi henuz yapilmadi.
- Qdrant aktarimi ve FR-64 uctan uca kabul testi ayri degerlendirilir.
