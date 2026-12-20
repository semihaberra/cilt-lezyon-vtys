# Birlesik SQL Kurulumu ve Veri Butunlugu Testleri

Hazirlayan: Nehir Mani
Tarih: 11 Aralik 2026

## Kurulum ortami

- PostgreSQL 17
- pgvector 0.8.7
- Izole Docker test konteyneri
- Bos veritabani
- Veritabani adi: vtys

## SQL kaynaklari

| Betikler | Dal | Test edilen commit |
|---|---|---|
| 001-008 | nehir/erd | 1ea9b2f |
| 009 | semiha/eposta-tetikleyici | 4523508 |
| 010-011 | nehir/vaka-deposu | 37e70db |

## Birlesik kurulum sonuclari

- 11 SQL betigi basariyla calistirildi.
- 16 tablo olusturuldu.
- 16 birincil anahtar olusturuldu.
- 20 yabanci anahtar olusturuldu.
- 14 CHECK kisiti olusturuldu.
- 4 UNIQUE kisiti olusturuldu.
- 12 normal gorunum olusturuldu.
- 1 somutlastirilmis gorunum olusturuldu.
- RLS politikalari ve roller olusturuldu.
- Paylasim e-posta tetikleyicisi kuruldu.
- Gecici test konteyneri temizlendi.

## Gercek veri butunlugu

| Kontrol | Sonuc |
|---|---:|
| Kontrol edilen yabanci anahtar | 20 |
| Yetim kayit | 0 |
| Goruntu | 43141 |
| CLIP vektoru | 43141 |
| BiomedCLIP vektoru | 43141 |
| Toplam vektor | 86282 |
| Minimum vektor boyutu | 512 |
| Maksimum vektor boyutu | 512 |

Her iki modelin HNSW indeksi mevcuttur.

HNSW parametreleri:
- m = 16
- ef_construction = 64
- Uzaklik: kosinus

## Sinirlamalar

006_guvenlik.sql betigi vtys veritabani adini
dogrudan kullanmaktadir. Birlesik kurulum testi
ortak Docker yapilandirmasindaki vtys adi ile
basariyla tamamlanmistir.

O tarihte 012 numarali olan RRF taslak betigi bu teste dahil
edilmemistir.

SQL dosyalari ilgili Git dallarindan okunmustur.
Ana dalda birlestirme henuz yapilmamistir.

Bos sema kurulumunda model verileri bulunmadigi
icin HNSW indeksleri gercek veritabani uzerinde
ayrica kontrol edilmistir.

Gercek veritabani kayitlari degistirilmemistir.

## Ek kurulum ve paylasim testleri

Tarih: 11 Aralik 2026

| Betikler | Dal | Test edilen commit |
|---|---|---|
| 001-009 | nehir/erd | afab8c6 |
| 010-011 | nehir/vaka-deposu | 37e70db |

PR #13 ile Semiha'nin 009_eposta_tetikleyici.sql
dosyasi nehir/erd dalina birlestirilmistir.

Birlestirme sonrasi 001-011 temiz kurulum testi
basariyla tamamlanmistir.

### Paylasim listeleme fonksiyonlari sonrasi kurulum

| Betikler | Dal | Test edilen commit |
|---|---|---|
| 001-009 | nehir/erd | 984adcf |
| 010-011 | nehir/vaka-deposu | 37e70db |

- 11 SQL betigi basariyla calistirilmistir.
- 16 tablo, 20 yabanci anahtar ve 12 normal gorunum korunmustur.
- 1 somutlastirilmis gorunum mevcuttur.
- Paylasim tablosundaki RLS politika sayisi 6 olmustur.
- paylasim_okuma_sahibi rolu olusturulmustur.
- E-posta tetikleyicisi korunmustur.
- pgvector surumu 0.8.7 olarak dogrulanmistir.

### Paylasim islev ve guvenlik testleri

18 testin tamami basarilidir.

- Hekimler arasinda veri izolasyonu
- Hastalar arasinda veri izolasyonu
- Hekim adi ve hasta e-postasinin dogru okunmasi
- Geri alinan paylasimin hastadan gizlenmesi
- Pasif hesaplarin engellenmesi
- Yetkisiz rol ve kimliklerin engellenmesi
- Kullanici tablosuna dogrudan erisimin engellenmesi
- Sifre ve davet token ozetlerinin korunmasi
- E-posta tetikleyicisiyle uyumluluk
- Paylasim olusturma denetim kayitlariyla uyumluluk

Test dosyasi:
nehir/erd:veritabani/testler/test_008_paylasim_okuma.sql

Fonksiyonlar mevcut PostgreSQL veritabanina da uygulanmistir.

Uygulama sonrasi veri sayilari:
- Goruntu: 43141
- Toplam vektor: 86282

Testler izole konteynerlerde yapilmistir.
Gecici konteynerler temizlenmistir.

O tarihte 012 numarali olan RRF taslagi kurulum testine dahil edilmemistir.
Gercek Streamlit entegrasyonu henuz tamamlanmamistir.
O tarihte FR-67 goruntuleme ve geri alma denetim kayitlari beklemekteydi.

## Guncel birlesik kurulum - 15 Aralik 2026

| Betikler | Kaynak | Commit |
|---|---|---|
| 001-009 | origin/main | 7f64049 |
| 010-011, 013-016 | nehir/vaka-deposu | 552faf8 |

Test betigi commit: 11dde9b

| Kontrol | Sonuc |
|---|---:|
| SQL dosyasi | 15 |
| Tablo | 17 |
| Birincil anahtar | 17 |
| Yabanci anahtar | 20 |
| CHECK kisiti | 18 |
| UNIQUE kisiti | 4 |
| Normal gorunum | 12 |
| Somutlastirilmis gorunum | 1 |
| Yeni RRF sutunu | 6 |
| Guvenli hesap fonksiyonu | 8 |
| Guvenli sistem ayari fonksiyonu | 2 |

Ek kontroller:

- Yabanci anahtar kisitlari dogrulanmistir.
- IndeksTesti bellek alani NULL kabul eder.
- Sistem ayarinin varsayilani pgvector'dur.
- Giris ve uygulama rolleri ayrilmistir.
- Kullanici tablosuna dogrudan okuma engellenmistir.
- E-posta tetikleyicisi korunmustur.
- pgvector surumu 0.8.7 olarak dogrulanmistir.
- Gecici konteyner temizlenmistir.

015 hesap fonksiyonlari: 20 islevsel kontrol basarili.
016 sistem ayari: 14 kontrol basarili.
Sorgu tutarliligi: 7 kontrol basarili.

Paylasim islemlerinde 37, yonetici hesap islemlerinde
36 onceki islev ve guvenlik testi basarilidir.

012 numarali betik Semiha'ya ayrilmistir.
RRF betiginin guncel numarasi 014'tur.

014-016 asil veritabanina henuz kalici uygulanmamistir.
012 dahil nihai kurulum testi tamamlanmistir. Gercek uygulamanin ortak kabul testi beklemektedir.

Onceki bolumlerdeki gercek veri sayilari ve yetim kayit
kontrolleri daha onceki veritabani testlerine aittir.

## Guncel birlesik kurulum ve regresyon testi - 15 Aralik 2026

Izole PostgreSQL 17 ve pgvector 0.8.7 ortaminda test edilmistir.

Kurulum kaynaklari:

- 001-009: origin/main, 7f64049
- 012: Semiha PR #20, 4b8b91a
- 010, 011, 013-016: nehir/vaka-deposu guncel calisma dosyalari

| Kontrol | Sonuc |
|---|---|
| SQL kurulumu | 16/16 |
| Tablo sayisi | 17 |
| Dogrulanmis yabanci anahtar | 20/20 |
| 007 kullanici yonetimi | 36/36 |
| 008 paylasim denetimi | 19/19 |
| 008 paylasim okuma | 18/18 |
| 009 e-posta | 6/6 |
| 012 davet ve gonderici | 12/12 |
| 015 KVKK erisim kontrolu | 14/14 |
| Toplam SQL davranis testi | 105/105 |

011 ile vtys_hata_giris LOGIN rolu otomatik kuruluma eklenmistir.
INSERT ve sequence USAGE yetkileri dogrulanmistir.
SELECT, UPDATE ve DELETE yetkilerinin bulunmadigi test edilmistir.

014, 015 ve 016 betikleri BEGIN/COMMIT ile atomik hale getirilmistir.
Python testlerinin rollback davranisini korumak icin
sql_test_yardimci.py eklenmistir.

015 ile davet_kabul fonksiyonunun EXECUTE yetkisi
uygulama_kimlik_giris rolune tasinmistir.
Uygulama ve e-posta gonderici rollerinin erisimi engellenmistir.

012 daha sonra kurulursa davet yetkileri yeniden uyumlandirilmalidir.

KVKK onayi olmayan hastanin dogrudan tablo erisimi,
paylasim listelemesi ve goruntuleme kaydi engellenmistir.
Onay sonrasi kendi aktif paylasimina erisim dogrulanmistir.
Hekimlerin paylasim islemleri korunmustur.

008 testlerinin hasta kayitlari KVKK kosuluna,
012 testlerinin davet kabul cagrilari yeni kimlik rolune
test sirasinda gecici olarak uyarlanmistir.
Kalici 012 test duzenlemesi Semiha ile koordine edilecektir.

Gecici kayitlar rollback ile geri alinmis,
izole Docker konteyneri ve test birimleri temizlenmistir.

Gercek CLIP testi Semiha tarafindan basarili tamamlanmistir.
Kontrollu testler 20/20 gecmistir.

Dilara, 43141 goruntulu veriyle gercek arayuz entegrasyonunu
kendi ortaminda tamamladigini bildirmistir.
Ortak kabul testi ayrica yapilacaktir.

Bu testler asil PostgreSQL veritabani semasini degistirmemistir.
Yeni kimlik rolunun sifreli gercek baglanti testi ve
guncellenen Python testlerinin islevsel regresyonu beklemektedir.


## Kalici kurulum ve regresyon - 16 Aralik 2026

| Test | Sonuc |
|---|---|
| Kullanici hesap fonksiyonlari | 20/20 |
| RRF sorgu gecmisi | 12/12 |
| Sistem ayarlari | 14/14 |
| Python regresyon toplami | 46/46 |
| SQL davranis testleri | 105/105 |
| Gercek kimlik baglantisi | 7/7 |
| Toplam davranis ve baglanti kontrolu | 158/158 |

Python testlerinde gecici sema ve kayitlar rollback
ile geri alinmistir.

Kalici guncelleme oncesinde 215191173 baytlik PostgreSQL
yedegi alinmistir. Arsiv okunabilirlik kontrolu basarilidir.
Bu yeni yedek icin tam geri yukleme testi yapilmamistir.

011, 012, 014, 015 ve 016 tek transaction icinde
asil veritabanina basarili uygulanmistir.

012 kaynagi: 4b8b91a.
Nehir SQL duzenlemeleri: 58a6492.

| Veri | Once | Sonra |
|---|---:|---:|
| Goruntu | 43141 | 43141 |
| Kopya | 436 | 436 |
| Vektor | 86282 | 86282 |

Varsayilan vektor veritabani pgvector olarak dogrulanmistir.

Dort LOGIN rolunde superuser ve BYPASSRLS yetkisi yoktur.

Gercek uygulama_kimlik_giris baglantisinda:

- Dogru kullanici rolu dogrulandi.
- Giris fonksiyonu yetkisi dogrulandi.
- Davet kabul yetkisi dogrulandi.
- Dogrudan kullanici okuma yetkisi bulunmuyor.
- E-posta gonderici yetkisi bulunmuyor.
- Sistem ayari degistirme yetkisi bulunmuyor.
- Olmayan kullanici sorgusu bos sonuc donduruyor.

Ortak Streamlit kabul testi ve guncel ekip dallarinin
nihai birlestirilmesi beklemektedir.


## Nihai SQL entegrasyon testi - 17 Aralik 2026

Dal: nehir/nihai-entegrasyon
Taban commit: 00af53f (PR #26 birlestirildikten sonra)

Test komutu:

    python -m testler.kurulum_birlesik_test

Ortam:
- Izole ve bos PostgreSQL 17 Docker konteyneri
- pgvector 0.8.7
- 001-017 yerel SQL betikleri

| Test | Sonuc |
|---|---:|
| 007 Kullanici yonetimi | 36/36 |
| 008 Paylasim denetimi | 19/19 |
| 008 Paylasim okuma | 18/18 |
| 009 E-posta tetikleyicileri | 6/6 |
| 012 Davet ve e-posta | 13/13 |
| 015 KVKK erisimi | 14/14 |
| 017 Davetli hasta denetimi | 3/3 |
| Toplam | 109/109 |

Kurulum sonuclari:
- 17 SQL betigi basarili.
- 17 tablo, 20 yabanci anahtar.
- 12 gorunum ve 1 somutlastirilmis gorunum.
- Gecici test konteyneri temizlendi.

017 testleri:
1. Davetli hasta hesabi icin denetim kaydi dogru.
2. Mevcut hastayla paylasimda hesap denetimi tekrarlanmiyor.
3. Hata durumunda hesap, paylasim, kuyruk ve denetim rollback uyumlu.

### Kalici veritabanina uygulama

017 migration oncesinde bulut disinda PostgreSQL yedegi alindi.
Yedek boyutu: 215223994 bayt.
pg_restore -l denetimi basarili.
Bu yedek icin tam geri yukleme testi yapilmamistir.

017 migration BEGIN/COMMIT ile basariyla uygulandi.

| Veri | Migration sonrasi |
|---|---:|
| Goruntu | 43141 |
| Kopya | 436 |
| Vektor | 86282 |

Veri sayilari korunmustur.

### FR-49 metadata dogrulama

| Kontrol | Sonuc |
|---|---:|
| ISIC2020 | 33126 |
| HAM10000 | 10015 |
| Toplam goruntu | 43141 |
| Resmi ISIC kopyalari | 425 |
| Ek kopyalar | 11 |
| Toplam kopya | 436 |
| Kopya olmayan goruntu | 42705 |
| Bulunamayan kopya cifti | 0 |
| Metadata hatasi | 10 |
| Uyari | 1008 |
| Sorun bulunan farkli goruntu | 857 |

10 hatanin tamami kaynak metadata tutarsizliklaridir:
9 lezyon kimligi farki ve 1 anatomik bolge farki.
Ortak kopya isaretlemesinde uyumsuzluk raporlanmamistir.

Onceki 46 Python testi ve 7 gercek baglanti kontrolu
bu calistirmada tekrarlanmamistir. Onceki sonuclari korunur.


## Birlesik kurulum testi - 018 dahil (17 Aralik 2026)

- Izole ve bos PostgreSQL 17 Docker konteyneri.
- pgvector 0.8.7.
- 001-018 migration betiklerinin tamami basariyla uygulandi.
- 17 tablo ve 20 yabanci anahtar dogrulandi.
- Migration secimi dinamik hale getirildi.

| Test | Sonuc |
|---|---|
| 007 Kullanici ve yetkilendirme | 36/36 |
| 008 Paylasim denetimi | 19/19 |
| 008 Paylasim okuma | 18/18 |
| 009 E-posta tetikleyicileri | 6/6 |
| 012 Davet ve e-posta | 13/13 |
| 015 KVKK erisimi | 14/14 |
| 017 Davetli hasta denetimi | 3/3 |
| 018 E-posta gonderim kosullari | 7/7 |
| Toplam | 116/116 |

Gecici test konteyneri temizlendi.
Asil vaka veritabanina veri yazilmadi.
Bu sonuc SQL testlerini kapsar; gercek SMTP ve arayuz
kabul testleri bu calistirmanin kapsaminda degildir.

## Birlesik kurulum testi - 019 dahil (18 Aralik 2026)

Testler izole PostgreSQL konteynerlerinde gerceklestirildi.
Ana vaka veritabanina yazma yapilmadi.

### Sema ve veri kontrolleri

| Kontrol | Sonuc |
|---|---:|
| Migration kurulumu | 19/19 |
| Tablo | 17 |
| Primary key | 17 |
| Foreign key | 20 |
| CHECK kisiti | 18 |
| UNIQUE kisiti | 5 |
| Gorunum | 12 |
| Somutlastirilmis gorunum | 1 |
| Mevcut goruntu sayisi | 43141 |
| Benzersiz dosya yolu sayisi | 43141 |
| NULL, bos veya tekrarlanan dosya yolu | 0 |

### Regresyon testleri

| Test grubu | Sonuc |
|---|---:|
| 007 Kullanici yonetimi | 36/36 |
| 008 Paylasim denetimi | 19/19 |
| 008 Paylasim okuma | 18/18 |
| 009 E-posta tetikleyicisi | 6/6 |
| 012 Davet ve e-posta | 13/13 |
| 015 KVKK erisimi | 14/14 |
| 017 Davetli hasta denetimi | 3/3 |
| 018 E-posta gonderim kosullari | 7/7 |
| 019 Dosya yolu benzersizligi | 5/5 |
| Toplam SQL testi | 121/121 |
| PgvectorDeposu | 13/13 |
| Otomatik veri yukleme | 9/9 |
| PR #27 ile ortak depo testi | 6/6 |

### 019 dogrulamalari

- Farkli dosya yollari kabul edildi.
- Ayni dosya yoluyla farkli goruntu ekleme reddedildi.
- Cakisan UPDATE islemi engellendi.
- Varsayilan tekrar yukleme davranisi korundu.
- Cakisma halinde toplu islem geri alindi.
- Test kayitlari temizlendi.

PR #27'nin 87a2c00 commit'indeki yalnizca_yeni parametresi
ile yapilan ortak testte mevcut vektorlerin korundugu,
dosya yolu cakismasinda tum islemin geri alindigi ve
hata sonrasinda yeni kayit eklenebildigi dogrulandi.

Toplam 149 regresyon senaryosu basarilidir.
019'un 5 SQL testi, 121 SQL testinin icindedir.
Python testleri izole veritabanina gecici olarak uyarlandi.
On dogrulama, 17 Aralik'ta #31 betiginin 019 eklenmis gecici kopyasiyla yapildi.
18 Aralik'ta nehir/dosya-yolu-kisiti dalinda birlesik test tekrar calistirildi.
015 KVKK erisim testi ayri blokta calistirildi ve 14/14 basarili oldu.
001-019 kurulumunda toplam 121/121 SQL regresyon testi basarilidir.
Bu sonuclar gercek veritabanina kalici migration uygulamasini,
canli SMTP gonderimini veya Qdrant uctan uca aktarimini kapsamaz.
