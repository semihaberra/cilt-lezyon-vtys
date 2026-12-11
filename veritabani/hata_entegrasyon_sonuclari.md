# Hata Yonetimi ve Entegrasyon Testleri

Hazirlayan: Nehir Mani
Tarih: 11 Aralik 2026
Gereksinimler: FR-66, DBR-105, DBR-106

## Uygulanan mekanizmalar

- SQLSTATE kodlariyla hata siniflandirma
- Benzersizlik, yabanci anahtar ve CHECK ihlalleri
- Baglanti hatalarinda en fazla uc deneme
- Denemeler arasinda 1 ve 2 saniye bekleme
- Riskli yazma islemlerinin otomatik tekrarlanmamasi
- Basarisiz islemlerde rollback
- Bagimsiz baglanti ile hata kaydi
- Hata kaydi basarisiz olsa bile asil hatanin korunmasi
- Kullaniciya anlasilir hata mesaji uretilmesi

## Veritabani rolleri

vtys_hata_yazici:
- NOLOGIN
- HataKaydi tablosunda sinirli INSERT yetkisi
- Ilgili sequence icin USAGE yetkisi

vtys_hata_giris:
- LOGIN
- vtys_hata_yazici rolu uyesi
- Yonetici veya BYPASSRLS yetkisi yok

Yetki betigi:
veritabani/pgvector/011_hata_kayit_yetkileri.sql

## Baglanti degiskenleri

POSTGRES_DSN: Bakim ve yonetim baglantisi
POSTGRES_UYGULAMA_DSN: Uygulama baglantisi
POSTGRES_HATA_DSN: Bagimsiz hata kayit baglantisi

Hata kaydi icin yonetici baglantisi kullanilmaz.
Sifreler ve gercek baglanti adresleri Git deposuna eklenmez.

## Test sonuclari

| Test grubu | Basarili kontrol |
|---|---:|
| Hata yonetimi | 19 |
| Hata entegrasyonu | 18 |
| Gercek baglanti ve yetkiler | 10 |
| Gercek hata kaydi | 6 |
| Toplam | 53 |

Tum kontroller basarilidir.

Gercek uygulama giris baglantisinda 22P02 SQLSTATE
kodlu kontrollu bir hata olusturulmustur.
Ana islem geri alindiktan sonra hata bagimsiz
baglanti ile kaydedilmis ve yonetim baglantisiyla
dogrulanmistir.

Yalnizca olusturulan gecici test kaydi temizlenmistir.

## Sinirlamalar ve kalan entegrasyon

Gercek hata kayit baglantisi yerel Docker ortaminda
dogrulanmistir.

Streamlit arayuzundeki hata mesajlarinin ve otomatik
hata yonetiminin uctan uca testi ekip entegrasyonunda
yapilacaktir.

Diger ekip uyelerinin ortaminda hata giris hesabi
guvenli bicimde olusturulmali ve POSTGRES_HATA_DSN
ortam degiskeni tanimlanmalidir.
