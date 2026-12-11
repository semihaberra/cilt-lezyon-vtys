# PostgreSQL ve pgvector Kurulum ve Kullanim Rehberi

Hazirlayan: Nehir Mani
Guncelleme: 11 Aralik 2026

## 1. Ortam

- PostgreSQL 17
- pgvector 0.8.7
- Python
- psycopg
- pgvector Python paketi
- NumPy
- pandas
- pyarrow
- Docker Desktop

PostgreSQL konteyneri: vtys_postgres
Veritabani: vtys
Yerel port: 5433
Islemci siniri: 4 CPU
Bellek siniri: 6 GiB
RAM ve swap toplam siniri: 12 GiB

Onceki performans on deneyleri 3 GiB siniri altinda
gerceklestirilmistir.

## 2. SQL kurulum sirasi

| Sira | Dosya | Kaynak dal |
|---|---|---|
| 001 | 001_uzanti.sql | nehir/erd |
| 002 | 002_tablolar.sql | nehir/erd |
| 003 | 003_kisitlar.sql | nehir/erd |
| 004 | 004_indeksler.sql | nehir/erd |
| 005 | 005_gorunumler.sql | nehir/erd |
| 006 | 006_guvenlik.sql | nehir/erd |
| 007 | 007_davet_kullanici.sql | nehir/erd |
| 008 | 008_paylasim_fonksiyonlari.sql | nehir/erd |
| 009 | 009_eposta_tetikleyici.sql | nehir/erd |
| 010 | 010_vektor_indeksleri.sql | nehir/vaka-deposu |
| 011 | 011_hata_kayit_yetkileri.sql | nehir/vaka-deposu |

012 numarali RRF betigi taslak durumundadir.
Ortak sema kesinlesmeden uygulanmamalidir.

001-011 betikleri izole ve bos PostgreSQL ortaminda
basariyla test edilmistir.

006 numarali betik vtys veritabani adini kullanir.

Mevcut veri bulunan veritabaninda tum kurulum
betikleri kontrolsuz olarak yeniden calistirilmamalidir.

## 3. Baglanti degiskenleri

POSTGRES_DSN:
Yonetim, veri yukleme, indeks ve bakim islemleri.

POSTGRES_UYGULAMA_DSN:
Sinirli yetkili uygulama baglantisi.

POSTGRES_HATA_DSN:
Bagimsiz hata kayit baglantisi.

Uygulama baglantisi uygulama_giris hesabi ile kurulur.
Hata kaydi vtys_hata_giris hesabi ile yazilir.

Giris hesaplarinin sifreleri her ortamda guvenli
bicimde ayarlanmalidir.

Sifreler ve gercek DSN degerleri Git deposuna eklenmez.

## 4. Ust veri dogrulama

Depo ana klasorunden:

    python veritabani/veri-dogrulama/ortak_veri_kontrol.py

Girdi:
veri/ust_veri.parquet

Cikti:
veri/dogrulama_raporu.csv

Goruntu kimlikleri, lezyonlar, hasta bilgileri,
yas, cinsiyet, teshis ve veri tutarliligi kontrol edilir.

Gerekli metadata, kopya listesi ve vektor dosyalari
Semiha tarafindan saglanir.

## 5. Toplu veri yukleme

Once komut seceneklerini kontrol edin:

    python -m veritabani.veri_yukle --help

On kontrol:

    python -m veritabani.veri_yukle --veri veri

Gercek yukleme:

    python -m veritabani.veri_yukle --veri veri --uygula

Vektor klasoru farkli ise --vektor-klasoru
parametresi kullanilir.

Gercek yukleme yalnizca hedef veritabani ve girdi
dosyalari dogrulandiktan sonra yapilmalidir.

Vektorler COPY ile toplu olarak yuklenir.
Hatali yuklemede transaction geri alinir.

## 6. Vektor indekslerinin kurulmasi

Vektor yukleme tamamlandiktan sonra yonetim
baglantisi ile SQL komutlari calistirilir.

    SELECT vektor_indeksi_olustur('clip', 'hnsw', 16, 64);
    SELECT vektor_indeksi_olustur('biomedclip', 'hnsw', 16, 64);

Mevcut indeksler varsa yeniden olusturulmaz.

Indeksleri listeleme:

    SELECT * FROM vektor_indekslerini_listele();

IVFFlat ve halfvec alternatifleri de desteklenir.

Indeks silme ve yeniden olusturma islemleri
yalnizca yetkili bakim baglantisiyla yapilir.

Toplu yukleme sonrasinda uygun bakim penceresinde:

    VACUUM ANALYZE public.goruntu_vektoru;

## 7. Python veri erisim katmani

depo.py:
Ortak VakaDeposu arayuzu, Filtre ve Sonuc siniflari.

pgvector_depo.py:
PostgreSQL vektor aramasi ve toplu veri yukleme.

pgvector_islemler.py:
Vektor okuma, guncelleme, silme ve diger islemler.

pgvector_guvenli_depo.py:
Hata yakalama ve guvenli yeniden deneme.

oturum.py:
Uygulama oturumu ve rol kontrolu.

oturumlu_pgvector_depo.py:
RLS uyumlu veri erisim katmani.

Uygulamanin klinik veri erisiminde sinirli yetkili
oturum kullanilmalidir. Yonetim baglantisi dogrudan
arayuzde kullanilmamalidir.

## 8. Arama ve sorgu islemleri

- Normal benzer vaka aramasi
- Yas, cinsiyet, bolge ve teshis filtreleri
- Lezyon ve hasta dislama
- Lezyon bazinda gruplu arama
- En dusuk benzerlik esigi
- CLIP ve BiomedCLIP model secimi
- Sorgu kaydi ve geri bildirim
- Sorgu gecmisi ve yeniden arama
- Geri bildirimle onerilen yeni arama

RRF kayit ve gecmis destegi PostgreSQL tarafinda
test edilmistir ancak ortak sema taslak durumundadir.

Metin aramasi veritabani entegrasyonu test edilmistir.
Gercek CLIP kodlayicisiyla son entegrasyon beklemektedir.

## 9. Raporlama

005_gorunumler.sql:
Rapor gorunumleri, pencere fonksiyonlari, ROLLUP,
somutlastirilmis gorunum ve JSON rapor fonksiyonlari.

rapor_yenile.py:
Somutlastirilmis gorunum yenileme islemleri.

rapor_test_sonuclari.md:
Raporlama ve performans testlerinin sonuclari.

## 10. Hata yonetimi

hata_yonetimi.py:
SQLSTATE, hata siniflandirma ve bagimsiz hata kaydi.

Baglanti hatalarinda guvenli okuma islemleri
en fazla uc kez denenir.

Bekleme sureleri 1 ve 2 saniyedir.
Riskli yazma islemleri otomatik tekrarlanmaz.

## 11. Testler

    python -m testler.kurulum_birlesik_test
    python -m testler.pgvector_depo_test
    python -m testler.pgvector_filtre_test
    python -m testler.pgvector_islemler_test
    python -m testler.pgvector_indeks_test
    python -m testler.sorgu_kayit_test
    python -m testler.sorgu_gecmisi_test
    python -m testler.hata_yonetimi_test
    python -m testler.hata_entegrasyon_test

Testler calistirilmadan once ilgili ortam
degiskenleri ve kaynak dallar hazir olmalidir.

Birlesik kurulum testi mevcut dallardan SQL okur.
Dallar birlestirildiginde kaynak yolu guncellenmelidir.

## 12. Bilinen eksikler

- RRF ortak sema ve Qdrant entegrasyonu
- IndeksTesti tablosuna deney sonuclarinin aktarimi
- Gercek CLIP metin kodlayicisi entegrasyonu
- Ortak PostgreSQL-Qdrant kiyaslamasi
- Yedekleme ve geri yukleme entegrasyonu
- Streamlit uctan uca uygulama testleri

Filtreli aramalarda 200 ms performans hedefi
henuz tum senaryolarda saglanmamistir.

## Ek: Guvenli paylasim listeleme fonksiyonlari

Fonksiyonlar 008_paylasim_fonksiyonlari.sql
dosyasinda tanimlidir.

Kaynak: nehir/erd, commit 984adcf.

Hekim oturumu:

    SELECT * FROM public.hekim_paylasimlari();

Donen alanlar:
- paylasim_id
- sorgu_id
- hekim_id
- hasta_id
- hasta_eposta
- hekim_notu
- kontrol_onerisi
- paylasim_zamani
- aktif_mi

Hasta oturumu:

    SELECT * FROM public.hasta_paylasimlari();

Donen alanlar:
- paylasim_id
- hasta_id
- hekim_id
- hekim_adi
- hekim_notu
- kontrol_onerisi
- paylasim_zamani

Fonksiyonlar parametre almaz.
Kimlik ve rol bilgisi guvenilir uygulama oturumundan gelir.
app.kullanici_id ve app.rol ayni transaction icinde ayarlanmalidir.
Uygulama oturumu postgres kullanicisi ile acilmamalidir.

Hekim yalnizca kendi paylasimlarini listeler.
Hasta yalnizca kendisine ait aktif paylasimlari listeler.
Pasif hesaplar reddedilir.

Kullanici tablosuna genel SELECT yetkisi verilmemelidir.
Hasta ekraninda teshis dagilimi, benzerlik skoru ve risk
bilgisi gosterilmemelidir.

Paylasim olusturma islemi public.paylasim_olustur
fonksiyonu ile yapilmalidir.

E-posta kuyru?u icin 009 numarali betik gereklidir.
009 betigi artik nehir/erd dalinda bulunmaktadir.

Kurulum ve 18 islev guvenlik testi basarilidir.
Gercek Streamlit entegrasyonu ayrica tamamlanmalidir.
