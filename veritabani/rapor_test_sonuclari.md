# PostgreSQL Raporlama Testleri

Hazirlayan: Nehir Mani
Tarih: 11.12.2026

## 1. Veri seti

- Toplam goruntu: 43141
- Kopya goruntu: 436
- Aranabilir goruntu: 42705
- Aranabilir benzersiz lezyon: 40162
- Bilinen hastalara ait kopyasiz goruntu: 32692

## 2. Gereksinimler

- DBR-61: Sorgu sonuclarinin teshis dagilimi
- DBR-62: Bolge ve teshis capraz tablosu
- DBR-63: Yas gruplarina gore kotu huylu oran
- DBR-64: RANK ile bolge basina ilk uc teshis
- DBR-65: ROLLUP ile cok boyutlu ozet
- DBR-66: Hasta basina vaka sayilari
- DBR-67: Materialized view ve yenileme mekanizmasi
- DBR-68: Gunluk sorgu istatistikleri
- DBR-69: Hekim geri bildirim istatistikleri
- DBR-76: JSON cikti fonksiyonlari
- DBR-77: Denetim raporu
- FR-45: Filtre kullanim istatistikleri

## 3. Dogruluk ve guvenlik testleri

raporlar_test.py:
25 kontrol basarili.

filtre_raporu_test.py:
Alti filtre kategorisinin kullanim sayilari dogrulandi.
Hekim, hasta ve oturumsuz erisim engellendi.

Hekimlerin birbirlerinin sorgu, sonuc ve geri bildirim
kayitlarina raporlar uzerinden erisemedigi dogrulandi.

Hasta ve oturumsuz kullanicilarin klinik raporlara
erisemedigi dogrulandi.

Materialized view ve denetim tablosuna dogrudan
uygulama erisimi engellendi.

Gecici test kayitlari ROLLBACK ile geri alindi.

## 4. Performans olcumleri (NFR-12)

Uygulama veritabani rolu, yonetici oturum baglami.
Her rapor icin 3 tekrar.

| Gorunum | Ortalama (ms) | Maksimum (ms) | Satir |
|---|---:|---:|---:|
| v_bolge_teshis_dagilimi | 295.415 | 362.557 | 65 |
| v_yas_grubu_kotu_huylu | 94.037 | 107.194 | 6 |
| v_bolge_ilk_uc_teshis | 272.476 | 320.591 | 21 |
| v_cok_boyutlu_ozet | 666.397 | 693.707 | 151 |
| v_hasta_vaka_sayilari | 198.600 | 211.318 | 2056 |
| v_teshis_ozeti | 2.274 | 3.156 | 14 |
| v_gunluk_sorgu_istatistikleri | 2.918 | 4.911 | 0 |
| v_geri_bildirim_istatistikleri | 2.402 | 3.112 | 0 |
| v_sorgu_teshis_dagilimi | 3.525 | 4.314 | 0 |
| v_denetim_raporu | 17.685 | 48.841 | 0 |
| v_filtre_kullanim_istatistikleri | 1.885 | 2.318 | 0 |

Olculen 11 raporun tamami mevcut veri hacminde
2000 ms hedefini karsiladi.

## 5. Materialized view yenileme

REFRESH MATERIALIZED VIEW CONCURRENTLY kullanildi.

- Birinci yenileme: 136.493 ms
- Ikinci yenileme: 105.042 ms
- Lezyon toplami: 40162

Tek seferlik yenileme:

    python -m veritabani.rapor_yenile

Periyodik yenileme:

    python -m veritabani.rapor_yenile --aralik-saniye 3600

Yenileme yetkili bakim baglantisiyla yapilmalidir.

## 6. E-posta tetikleyicisi uyumlulugu

Semiha'nin 4523508 commit numarali 009 kodu,
iki ayri gecici Docker konteynerinde test edildi.

Test A:
Semiha'nin guncel dalindaki 001-009 dosyalari.

Test B:
Yeni 005 ve 006 raporlama ve guvenlik
duzenlemeleri dahil edilerek 001-009 kurulumu.

Her iki temiz kurulum basarili.
Her iki ortamda 6/6 e-posta tetikleyicisi testi basarili.
Ek rol, yetki ve rollback kontrolleri basarili.

Testler gercek e-posta gonderimini kapsamamaktadir.

## 7. Testlerin calistirilmasi

POSTGRES_DSN ortam degiskeni tanimlanmalidir.
Yerel test veritabaninda guncel sema ve veri seti bulunmalidir.

    python testler/raporlar_test.py
    python testler/filtre_raporu_test.py

## 8. Sinirlamalar ve entegrasyon

- Bos kullanim ve denetim tablolarindaki performans
  olcumleri yogun kullanim testi niteliginde degildir.
- Uygulama oturum baglami guvenilir kimlik dogrulama
  mekanizmasindan alinmalidir.
- Gercek Streamlit oturumu ile entegrasyon beklemektedir.
- Kalici periyodik yenileme Docker ortamiyla
  birlikte ayarlanacaktir.
- Uygulama mv_teshis_ozeti yerine v_teshis_ozeti okur.
- Filtre kullanim raporu kaydedilen degerleri sayar;
  kullanicinin elle secimini varsayilan degerden ayiramaz.
