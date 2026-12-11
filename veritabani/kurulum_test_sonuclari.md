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

012 numarali RRF taslak betigi bu teste dahil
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

012 RRF taslagi kurulum testine dahil edilmemistir.
Gercek Streamlit entegrasyonu henuz tamamlanmamistir.
FR-67 goruntuleme ve geri alma denetim kayitlari beklemektedir.
