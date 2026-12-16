# Sorgu Plani Incelemeleri ve Performans Iyilestirmeleri

Hazirlayan: Nehir Mani
Tarih: 11 Aralik 2026
Gereksinimler: DBR-85, DBR-107
Surum: PostgreSQL + pgvector

## 1. Deney ortami

- PostgreSQL 17 ve pgvector 0.8.7
- Docker: vtys_postgres
- Toplam goruntu: 43141
- Kopya olmayan goruntu: 42705
- Toplam vektor: 86282
- Vektor boyutu: 512
- Modeller: CLIP ve BiomedCLIP
- HNSW m: 16
- HNSW ef_construction: 64
- Varsayilan ef_search: 40

Sorgu planlari EXPLAIN ANALYZE ve BUFFERS
ile incelenmistir. Uygulama rolu ve bakim
baglantisi ayri olarak degerlendirilmistir.

## 2. Rapor sorgulari

| Gorunum | Calisma suresi (ms) | Satir |
|---|---:|---:|
| v_bolge_teshis_dagilimi | 238.986 | 65 |
| v_yas_grubu_kotu_huylu | 86.608 | 6 |
| v_bolge_ilk_uc_teshis | 310.328 | 21 |
| v_cok_boyutlu_ozet | 699.228 | 151 |
| v_hasta_vaka_sayilari | 191.022 | 2056 |
| v_teshis_ozeti | 0.522 | 14 |
| v_gunluk_sorgu_istatistikleri | 1.223 | 0 |
| v_geri_bildirim_istatistikleri | 0.437 | 0 |
| v_sorgu_teshis_dagilimi | 0.076 | 0 |
| v_denetim_raporu | 2.116 | 0 |
| v_filtre_kullanim_istatistikleri | 0.091 | 0 |

Tum olcumler 2000 ms hedefinin altindadir.
Ancak son bes gorunumun kaynak kullanim
tablolari olcum sirasinda bostur.

Planlarda Hash Join, Nested Loop, Index Scan,
Seq Scan, Aggregate, Sort ve WindowAgg
islemleri gorulmustur.

Verilerin buyuk bolumunu kullanan raporlarda
Seq Scan kullanimi tek basina hata degildir.

## 3. RLS kaynakli performans sorunu

Ilk uygulama rolu deneylerinde normal ve
gruplu vektor aramalarinda HNSW kullanilmamistir.

Planlayicinin tahmin ettigi satir sayilari ile
gercek satir sayilari arasinda buyuk fark
gozlenmistir.

CLIP normal arama:
- Uygulama rolu: 1354.957 ms
- Bakim baglantisi: 172.290 ms

Dogrudan vektor aramasinda RLS acikken HNSW
kullanilabildigi dogrulanmistir.

Goruntu tablosuyla birlestirilen sorguda
enable_sort ayariyla yapilan tani deneyinde
439.224 ms ve 1.369 ms olculmustur.

Bu degerler tekil olcumlerdir ve onbellek
etkisi icerebilir.

## 4. RLS iyilestirmesi

Yedi klinik tablonun klinik_okuma politikasi
oturum kontrolunu alt sorgu ile degerlendirecek
sekilde duzenlenmistir.

Eski ifade:

USING (
    current_setting('app.rol', true)
    IN ('hekim', 'yonetici')
)

Yeni ifade:

USING (
    (SELECT current_setting('app.rol', true)
        IN ('hekim', 'yonetici'))
)

RLS kapatilmamis ve uygulamaya yonetici
veritabani yetkisi verilmemistir.

| Model ve arama | Once (ms) | Sonra (ms) |
|---|---:|---:|
| CLIP normal | 1470.618 | 178.108 |
| CLIP yas ve cinsiyet | 451.738 | 495.633 |
| CLIP bolge ve teshis | 182.396 | 163.994 |
| CLIP gruplu | 1098.911 | 119.975 |
| BiomedCLIP normal | 1163.714 | 247.614 |
| BiomedCLIP yas ve cinsiyet | 453.868 | 393.477 |
| BiomedCLIP bolge ve teshis | 177.574 | 188.016 |
| BiomedCLIP gruplu | 1126.637 | 139.198 |

Normal ve gruplu aramalarda HNSW kullanimi
yeniden saglanmistir.

## 5. Recall ve guvenlik dogrulamasi

Her model ve arama turu icin bes kaynak
goruntu ile on dogrulama yapilmistir.

| Arama | ANN ortalama (ms) | Tam arama (ms) | Recall@10 |
|---|---:|---:|---:|
| CLIP normal | 162.610 | 895.969 | 1.00 |
| CLIP gruplu | 92.752 | 875.073 | 1.00 |
| BiomedCLIP normal | 155.675 | 826.189 | 1.00 |
| BiomedCLIP gruplu | 88.680 | 854.041 | 1.00 |

Gruplu aramada recall lezyon kimlikleri
uzerinden hesaplanmistir. Referans mevcut
gruplu aramanin exact_search modudur;
bagimsiz ve tum lezyonlari kapsayan bir
NumPy referansi degildir.

Yedi klinik tablo ve dort oturum durumu
icin 28 erisim kontrolu basarilidir.

Kalici politika guncellemesinden sonra:
- Oturum testleri: 27 kontrol
- Kontrollu metin arama: 20 kontrol
- Rapor testleri: 25 kontrol
- Filtre raporu: 9 kontrol

Toplam 81 regresyon kontrolu basarilidir.

Gercek CLIP metin kodlayicisi testi
ekip entegrasyonunda yapilacaktir.

RLS guncellemesi commit: 74dc314

## 6. Kopya tespiti

LATERAL JOIN sorgusu 20 ornek goruntu,
10 komsu, 0.99 esik ve 42 tohum ile
incelenmistir.

| Baglanti veya politika | Sure (ms) | HNSW |
|---|---:|---|
| Eski uygulama politikasi | 15481.137 | Hayir |
| Bakim baglantisi | 1989.877 | Evet |
| Yeni uygulama politikasi | 1066.826 | Evet |

Eski planda uq_goruntu_model indeksi
862800 kez taranmistir.

Yeni politika ile HNSW kullanimi saglanmis
ve tekil olcumde sure yaklasik %93 azalmistir.

## 7. Sorgu gecmisi ve hasta paylasimi

Gecici deney verileri:
- 20 hekim
- 100 hasta
- 6000 sorgu
- 60000 sorgu sonucu
- 3000 paylasim

Ilk olcum isinma olarak ayrilmis, sonraki
uc olcumun ortalamasi hesaplanmistir.

| Sorgu | Once (ms) | Sonra (ms) |
|---|---:|---:|
| Hekim sorgu gecmisi | 1.150 | 0.539 |
| Sorgu sonuc detayi | 0.280 | 0.312 |
| Hasta aktif paylasim listesi | 0.216 | 0.083 |

Eklenen indeksler:

- idx_sorgu_hekim_zaman
- idx_paylasim_hasta_zaman_aktif

Yeni indekslerin kullanildigi ve sorgu
sonuclarinin degismedigi dogrulanmistir.

Hekim baska hekimin sorgularini goremez.
Hasta yalnizca kendi aktif paylasimlarini gorur.
Hasta sorgu tablosuna erisemez.

Gecici deney kayitlari rollback ile
geri alinmistir.

Indekslerin yazma ve depolama maliyeti
bulundugu dikkate alinmalidir.

## 8. Filtreli arama son deneyi

Her model ve filtre senaryosu icin bes
kaynak goruntu kullanilmistir.

Ayni lezyon ve bilinen ayni hasta
sonuclardan haric tutulmustur.

Surelere veritabani baglantisi dahildir.

| Model ve filtre | Mevcut (ms) | Alternatif (ms) | Tam arama (ms) |
|---|---:|---:|---:|
| CLIP yas ve cinsiyet | 455.206 | 979.556 | 675.173 |
| CLIP bolge ve teshis | 230.688 | 620.897 | 289.737 |
| BiomedCLIP yas ve cinsiyet | 499.638 | 979.374 | 528.105 |
| BiomedCLIP bolge ve teshis | 212.343 | 641.458 | 221.286 |

Mevcut yontemde tum senaryolarda
Recall@10 = 1.00 bulunmustur.

Alternatif yontemde BiomedCLIP yas ve
cinsiyet recall degeri 0.98, digerleri
1.00 olarak olculmustur.

Hicbir senaryoda referansa gore eksik
sonuc gozlenmemistir.

enable_sort ayarinin kapatilmasi
performansi dusurdugu icin kalici
olarak uygulanmamistir.

## 9. Sonuc ve sinirlamalar

Kritik arama, raporlama, kopya tespiti,
sorgu gecmisi ve hasta paylasim sorgularinin
planlari incelenmistir.

RLS politikasi iyilestirilmis ve iki yeni
B-tree indeksi eklenmistir.

Normal ve gruplu aramalarin on dogrulama
ortalamalari 200 ms altindadir.

Filtreli aramalarda 200 ms hedefi henuz
tam olarak saglanamamistir.

Deneyler yerel ortamda sinirli sayida
ornekle gerceklestirilmistir.

Sonuclar kapsamli kiyaslama testlerinin
yerine gecmez. Iki sistemin ortak veri,
donanim ve sorgularla karsilastirilmasi
Sevval ile yapilacaktir.

Olcumler terminalde calistirilan deney
betiklerinden elde edilmistir. Bu belge
toplu sonuclari icerir; ham planlarin
tamamini veya otomatik deney betiklerini
icermez.
