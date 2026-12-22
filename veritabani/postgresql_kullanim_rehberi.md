# PostgreSQL ve pgvector Kurulum ve Kullanim Rehberi

Hazirlayan: Nehir Mani
Guncelleme: 17 Aralik 2026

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
| 001 | 001_uzanti.sql | main |
| 002 | 002_tablolar.sql | main |
| 003 | 003_kisitlar.sql | main |
| 004 | 004_indeksler.sql | main |
| 005 | 005_gorunumler.sql | main |
| 006 | 006_guvenlik.sql | main |
| 007 | 007_davet_kullanici.sql | main |
| 008 | 008_paylasim_fonksiyonlari.sql | main |
| 009 | 009_eposta_tetikleyici.sql | main |
| 010 | 010_vektor_indeksleri.sql | nehir/vaka-deposu |
| 011 | 011_hata_kayit_yetkileri.sql | nehir/vaka-deposu |

| 012 | E-posta yetkileri ve davet kabulu | Semiha (PR #20, entegrasyon testi basarili) |
| 013 | 013_indeks_testi_bellek.sql | nehir/vaka-deposu |
| 014 | 014_rrf_sorgu_kayitlari.sql | nehir/vaka-deposu |
| 015 | 015_kullanici_hesap_fonksiyonlari.sql | nehir/vaka-deposu |
| 016 | 016_sistem_ayarlari.sql | nehir/vaka-deposu |
| 017 | 017_davetli_hasta_denetimi.sql | nehir/nihai-entegrasyon |
| 018 | 018_eposta_gonderim_kosullari.sql | main (PR #21) |
| 019 | 019_goruntu_dosya_yolu.sql | Nehir - FR-64 |

014-016 betikleri test edilmis ve 16 Aralik 2026 tarihinde
asil veritabanina kalici olarak uygulanmistir.

001-019 betikleri izole ve bos PostgreSQL ortaminda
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
Bu LOGIN rolu 011 ile otomatik olusturulur ve vtys_hata_yazici rolunun sinirli yetkilerini alir.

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

Ortak RRF kayit ve gecmis destegi PostgreSQL ve
Qdrant entegrasyon testlerinde dogrulanmistir.

Metin aramasi veritabani entegrasyonu test edilmistir.
Gercek CLIP kodlayicisi entegrasyonu Semiha tarafindan test edildi. Kontrollu 20/20 test ve gercek CLIP testi basarili.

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

- FR-69 yapilandirma varsayilani ve arayuz entegrasyonu
- Ortak kiyaslama sonuclarinin nihai kabul ve rapor entegrasyonu
- Yedekleme ve geri yuklemenin nihai ekip entegrasyonu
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
009 betigi main dalina birlestirilmistir.

Kurulum ve 18 islev guvenlik testi basarilidir.
Gercek Streamlit entegrasyonu ayrica tamamlanmalidir.

## 13. Kullanici hesap fonksiyonlari (015)

Oturum oncesi kimlik baglantisi:

POSTGRES_KIMLIK_DSN

Ornek bicim:
postgresql://uygulama_kimlik_giris:SIFRE@127.0.0.1:5433/vtys

Bu yeni ortam degiskeni guvenilir uygulama sunucusunda
tanimlanmalidir. Gercek sifreler depoya eklenmez.

Giris fonksiyonlari:

    SELECT * FROM public.giris_bilgisi_oku(%s);
    SELECT public.giris_kaydi_olustur(%s, %s);

Giris bilgisi alanlari:
kullanici_id, ad_soyad, rol, aktif_mi, sifre_ozeti.

Eslesme yoksa bos sonuc doner.
Pasif hesaplar uygulamada reddedilir.
NULL sifre ozeti bcrypt ile dogrulanmaya calisilmaz.

Sifre girisinde bcrypt.checkpw kullanilir.
Google girisinde dogrulanmis OAuth kimligi ve e-posta
kontrol edilir. Davetli hasta icin davet akisi korunur.

Giris kaydi yalnizca basarili kimlik dogrulamasindan
sonra, sifre veya google yontemiyle olusturulur.

SQL fonksiyonlari tek basina kimlik dogrulama yapmaz.
Kimlik DSN'si istemciye veya son kullaniciya verilmez.

Oturumlu hesap fonksiyonlari:

    SELECT public.kendi_sifre_ozetini_oku();
    SELECT public.sifre_degistir(%s, %s);
    SELECT public.kvkk_onay_durumu();
    SELECT public.kvkk_onayla();
    SELECT public.hesap_silme_talebi_olustur();

Sifre degistirme parametreleri:
eski bcrypt ozeti, yeni bcrypt ozeti.

Once eski sifre uygulamada dogrulanir.
SQL fonksiyonu mevcut ozetin degismedigini kontrol eder.
Yeni ozet uygulamada bcrypt ile uretilir.

KVKK ve silme talebi hasta rolune ozeldir.
KVKK onayi olmayan hastanin paylasim erisimi 015 ile eklenen kisitlayici RLS politikasi tarafindan engellenir.
Tekrarlanan onay ve talep FALSE dondurur.
Silme talebi denetim kaydinda bekliyor olarak tutulur.
Hesap otomatik silinmez.

Kimlik ve rol guvenilir sunucu oturumundan gelir.
Kullanici tarafindan gonderilen kimlik dogrudan
oturum degiskeni olarak kullanilmaz.

## 14. Sistem genelinde veritabani secimi (016)

    SELECT public.vektor_veritabani_oku();

Aktif ve gecerli uygulama oturumu gerektirir.
pgvector veya qdrant doner.

    SELECT public.vektor_veritabani_degistir(%s);

Yalnizca aktif yonetici tarafindan kullanilabilir.
Degisiklikte TRUE, ayni secimde FALSE doner.

Ayar kullanicilara ozel degildir.
Her yeni aramada guncel ayar okunmalidir.
Arama ve kayit islemleri ayni secilen surumu kullanmalidir.
Gecmis sorgular kendi kayitli surumleriyle okunmalidir.

Ilk kurulum varsayilani pgvector'dur.
Yapilandirma dosyasindan ilk tercih aktarimi beklemektedir.

## 15. RRF ve Qdrant entegrasyonu

Ortak rrf_ara yontemi model siralarini, ayri benzerlikleri
ve birlesik RRF puanini saglar.

Qdrant rrf_ara_yerlesik ayri model siralarini vermez.
Bu yontemin RRF puani kosinus benzerligi degildir.

Arayuz, kayit, gecmis ve FR-72 icin ortak RRF kullanilir.
Yerlesik yontem Qdrant'a ozel hizli arama olarak korunur.

Qdrant sorgularinda iki vektor ayni sorgu_id altinda
sorgu_vektorleri koleksiyonuna yazilir.

PostgreSQL sorgu tablosunda Qdrant sorgularinin
vektor alanlari NULL tutulur.

Iki farkli veritabani tek atomik transaction paylasmaz.
Sorgu kaydinda hata olursa telafi islemi denenir.
Belirsiz commit sonucunda otomatik silme yapilmaz.

Bakim amacli kimlik tutarlilik kontrolu:

    python -m veritabani.sorgu_tutarliligi

POSTGRES_DSN ve QDRANT_OKUMA_ANAHTARI gerektirir.
PostgreSQL baglantisi RLS politikalarina takilmadan
tum sorgu kimliklerini okuyabilen yetkili bakim
hesabi ile kurulmalidir.

row_security = off tek basina RLS yetkisi vermez.
Yetkisiz baglantida sorgu hata verir.

POSTGRES_UYGULAMA_DSN ve POSTGRES_KIMLIK_DSN
bu bakim islemi icin kullanilmamalidir.
Yonetim DSN'si normal uygulama oturumuna verilmez.
Eksik ve sahipsiz kimlikleri raporlar, veri silmez.
Eszamanli yazma olmayan bakim penceresinde calistirilir.
Vektor icerigi dogrulamasi yapmaz.

Ek test komutlari:

    python -m testler.kullanici_hesap_test
    python -m testler.sistem_ayari_test
    python -m testler.sorgu_tutarliligi_test
    python -m testler.rrf_gecmis_test

Hesap testleri bcrypt kutuphanesini gerektirir.


## Kalici sema ve kimlik baglantisi

011, 012, 014, 015 ve 016 betikleri 16 Aralik 2026
tarihinde asil PostgreSQL veritabanina uygulanmistir.

012 icin Semiha'nin 4b8b91a surumu kullanilmistir.
Nihai birlestirmede guncel 012 surumu kontrol edilmelidir.

Kimlik baglantisi POSTGRES_KIMLIK_DSN degiskeni ile
uygulama_kimlik_giris hesabindan kurulur.

davet_kabul fonksiyonu bu hesap uzerinden cagrilir.
Uygulama rolu davet_kabul fonksiyonunu cagiramaz.

Kimlik rolu dogrudan kullanici tablosunu okuyamaz,
eposta gonderici fonksiyonlarini kullanamaz ve
sistem ayarlarini degistiremez.

Giris hesaplarinin sifreleri yerel ortamda belirlenir.
Sifreler GitHub'a eklenmez.


## 16. Nihai ER diyagrami ve kopya taramasi

ER diyagrami nehir/erd-final dalinda c4c6b35 commit'i
ile 17 tablolu guncel semaya uygun hale getirilmistir.

Kopya taramasi sonuclari:

- kopya_tarama_sonuclari.md
- kiyaslama/sonuclar/olasi_kopyalar_pgvector_clip_099.csv

CLIP modeli, 0.99 esik ve 10 komsu ile
42705 aranabilir goruntu taranmistir.

34 aday cift bulunmustur.
Mevcut kopya isaretleri degistirilmemistir.

Qdrant ile kimlik bazinda karsilastirma icin
Qdrant sonuc dosyasi gereklidir.


## Guncel kurulum ve dogrulama - 17 Aralik 2026

017 betigi davetli hasta hesabi olusturma denetimini ekler.
Mevcut fonksiyon imzasi ve erisim yetkileri korunur.

Yeni kurulumlarda 001-019 SQL betikleri sirayla uygulanir.
Mevcut kurulumlarda yedek alindiktan sonra yalnizca eksik
migration betikleri numara sirasiyla uygulanir.
018, e-posta gonderim kosullarini denetler ve iptal durumunu ekler.
019, goruntu tablosunda dosya_yolu benzersizligini saglar.

Birlesik kurulum testi:

    python -m testler.kurulum_birlesik_test

Test ayri bir gecici Docker konteynerinde calisir.
Gercek vaka veritabanina veri yazmaz.
Guncel sonuc: 121/121 SQL testi basarili (019 dahil).
Migration dosyalari dinamik olarak numara sirasiyla secilir.

FR-49 dogrulama:

    python veritabani/veri-dogrulama/ortak_veri_kontrol.py

Farkli rapor konumu belirtmek icin:

    python veritabani/veri-dogrulama/ortak_veri_kontrol.py --rapor dogrulama.csv

Girdiler:
- veri/ust_veri.parquet
- goruntu_isleme/kopyalar.csv

Varsayilan cikti:
- veri/dogrulama_raporu.csv

Guncel veri: 43141 goruntu, 436 kopya, 42705 kopyasiz goruntu.
Raporlanan kaynak metadata tutarsizliklari otomatik duzeltilmez.

Yedekler ve veri dosyalari Git deposuna eklenmemeli,
bulut esitleme klasorlerinde saklanmamalidir.

### 019 dosya yolu benzersizligi

019, public.goruntu tablosuna uq_goruntu_dosya_yolu
isimli UNIQUE kisitini ekler.

Mevcut kurulumda uygulanmadan once:

1. PostgreSQL yedegi alinmalidir.
2. Tekrarlanan dosya yollari kontrol edilmelidir.
3. Yazma islemleri durdurularak migration uygulanmalidir.
4. Kisitin ve kayit sayilarinin dogrulamasi yapilmalidir.

Kisit ayni dosya yolu metninin farkli goruntu kimlikleriyle
kaydedilmesini engeller. Dosya icerigi veya fiziksel dosya
esdegerligi denetimi yapmaz.

Migration bir kez uygulanir. Basarisizlik halinde islem
geri alinir. Kurulu kisit uzerine tekrar uygulanmaz.

019 regresyon testi:

    veritabani/testler/test_019_goruntu_dosya_yolu.sql

Test yalnizca izole test veritabaninda calistirilmalidir.
