# Veri Kaynakları ve Lisanslar (NFR-24)

## ISIC 2020 (SIIM-ISIC Melanoma Classification)
- **Kaynak:** International Skin Imaging Collaboration, https://challenge.isic-archive.com/data/
- **Kullanılan dosyalar:** ISIC_2020_Training_GroundTruth_v2.csv (teşhis, hasta, lezyon, klinik bilgiler), ISIC_2020_Training_Duplicates.csv (kopya listesi)
- **Görüntüler:** Aynı veri setinin 512×512 piksele küçültülmüş kopyası, https://www.kaggle.com/datasets/cdeotte/jpeg-melanoma-512x512
- **Lisans:** CC BY-NC 4.0. Kaggle sayfasında CC0 yazmasına karşın görüntüler ISIC 2020'ye ait olduğu için orijinal lisans geçerlidir.
- **Atıf:** SIIM-ISIC 2020 Challenge Dataset, International Skin Imaging Collaboration (2020), https://doi.org/10.34970/2020-ds01
- **Kayıt sayısı:** 33.126 görüntü, 2.056 hasta, 32.701 lezyon

## HAM10000
- **Kaynak:** https://www.kaggle.com/datasets/kmader/skin-cancer-mnist-ham10000
- **Kullanılan dosyalar:** HAM10000_metadata.csv, HAM10000_images_part_1, HAM10000_images_part_2
- **Lisans:** CC BY-NC-SA 4.0
- **Atıf:** Tschandl, P., Rosendahl, C., Kittler, H. (2018). The HAM10000 dataset, a large collection of multi-source dermatoscopic images of common pigmented skin lesions. Scientific Data, 5, 180161.
- **Kayıt sayısı:** 10.015 görüntü, 7.470 lezyon; hasta kimliği yok

## Kullanım koşullarına uyum
- Proje akademik ve ticari olmayan bir ders projesidir.
- Kaynaklar raporda ve bu dosyada gösterilir.
- Veri dosyaları depoya konmaz (`.gitignore`: `veri/`, `*.npy`, `*.parquet`) ve ekip dışında paylaşılmaz (NFR-07).

## Veri hazırlama kararları
- **Kopya görüntüler:** Kopyaların tek listesi `goruntu_isleme/kopyalar.csv` dosyasıdır ve `goruntu_isleme/kopya_listesi.py` ile üretilir. Liste iki kaynaktan oluşur: ISIC'in resmî kopya listesindeki 425 çift ve kendi vektör taramamızda bulunup piksel düzeyinde doğrulanan 11 ek çift (`goruntu_isleme/ek_kopyalar.csv`); toplam 436 kopya. Her çiftte ikinci görüntü kopya olarak işaretlendi (`kopya_mi`, `kopya_asil_id`). Kopyalar silinmedi ve kaynak değerleri değiştirilmedi; benzer vaka aramasında ve değerlendirmede kullanılmaz. Aramada kullanılan görüntü sayısı 42.705'tir (43.141 − 436).
- **Ek kopyaların bulunması:** Resmî liste eksikti ve HAM10000'i kapsamıyordu. Vektör taramasında 13 şüpheli çift bulundu. Vektör benzerliğinin yüksek olması iki görüntünün aynı olduğunu kanıtlamadığı için karar MD5 özeti ve piksel farkıyla verildi: aynı görüntü olan çiftlerde ortalama piksel farkı 0 (MD5 aynı) ya da 0,23 (yeniden sıkıştırma), farklı fotoğraflarda 6,98 ve 18,16 çıktı. Böylece 11 çift kopya olarak eklendi, 2 çift eklenmedi. Eklenen çiftlerin 2'si HAM10000'dedir. Sınırlama: aynı lezyonun ayrı ayrı çekilmiş fotoğrafları kopya sayılmaz; bunlar aramada aynı lezyonun hariç tutulmasıyla (DBR-92) ayıklanır.
- **Kaynak veri tutarsızlıkları:** ISIC listesindeki 8 çiftte aynı görüntü farklı lezyon kimlikleriyle, bir çiftte de (ISIC_2138357 / ISIC_5097912) farklı bölgelerle kayıtlıdır. Ek çiftlerin birinde lezyon kimliği farklı, hasta aynıdır. Bu nedenle aramada aynı hastanın görüntüleri de hariç tutulabilir (DBR-92). Bu tutarsızlıklar kaynak veriden gelir; ISIC listesindekiler doğrulama raporunda, ek çiftlerinki `kopya_listesi.py` çıktısında listelenir.
- **Durdurucu denetimler:** `veri_hazirla.py`, görüntü dosyası bulunamayan satır, iki kez geçen görüntü kimliği, kopya listesiyle tutmayan kopya sayısı veya kopya zinciri olduğunda hata verir ve `ust_veri.parquet` dosyasını yazmaz. `kopya_listesi.py` de kopya zinciri bulduğunda `kopyalar.csv` dosyasını yazmadan durur.
- **Kötü huylu teşhisler (HAM10000):** mel (melanom), bcc (bazal hücreli karsinom) ve akiec kötü huylu sayıldı. akiec grubu, kansere dönüşebilen aktinik keratoz ile erken evre bir deri kanseri olan intraepitelyal karsinomu birlikte içerir; literatürde bu grup genellikle kötü huylu sınıfta değerlendirilir.
- **Teşhis eşleştirmesi:** HAM10000'deki "bkl" (iyi huylu keratoz benzeri lezyon) seboreik keratoz, solar lentigo ve likenoid keratozu birlikte kapsadığı için ISIC'teki tek bir teşhisle birleştirilmedi; ayrı teşhis olarak tutuldu.
- **Bölge eşleştirmesi:** HAM10000'in ayrıntılı bölgeleri ISIC'in genel bölgelerine eşlendi (örneğin sırt, karın, göğüs → gövde; ayak → alt ekstremite). Orijinal değer `bolge_orijinal` sütununda saklanır.
- **Boş değerler:** Bilinmeyen yaş, cinsiyet, bölge ve HAM10000'deki hasta kimliği boş (NULL) bırakıldı; arayüzde "bilinmiyor" olarak gösterilir.
- **Yaş:** Her iki veri setinde yaşlar 5 yıllık aralıklara yuvarlanmıştır (0, 5, 10, ...). HAM10000'de yaşı 0 olan 39 görüntü 0–4 yaş grubu olarak kabul edildi: Görüntülerin hepsi iyi huylu ve çoğu nevüs ya da vasküler lezyon, yani çocuklukta beklenen teşhisler. Değer değiştirilmedi.