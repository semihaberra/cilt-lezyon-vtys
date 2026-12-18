# PostgreSQL Olası Kopya Taraması

Tarih: 16 Aralık 2026

## Deney koşulları

- Model: CLIP
- Aranabilir görüntü: 42705
- Hariç tutulan mevcut kopya: 436
- Benzerlik eşiği: 0.99
- Komşu sayısı: 10
- HNSW m: 16
- HNSW ef_construction: 64
- HNSW ef_search: 40
- Iterative scan: Açık
- Tam hassasiyetli vektörler
- HNSW indeks kullanımı sorgu planıyla doğrulandı.

## Sonuçlar

- Olası kopya çifti: 34
- Benzersiz görüntü: 66
- Aynı lezyona ait çift: 32
- Farklı lezyona ait çift: 2
- Ortalama benzerlik: 0.9923010066
- Minimum benzerlik: 0.9900634289
- Maksimum benzerlik: 0.9960460366
- Tarama süresi: 29.666 saniye
- Eksik değer: 0
- Tekrarlanan çift: 0

Qdrant taramasının özet sonuçları PostgreSQL ile uyumludur.
Görüntü kimliği bazında kesin karşılaştırma için Qdrant CSV
dosyası beklenmektedir.

Deney koşullarının eşitliği doğrulanmadan süre farkı
genel performans üstünlüğü olarak yorumlanmamalıdır.

Mevcut kopya kayıtları değiştirilmemiştir.
Bulunan çiftler yalnızca olası kopya adaylarıdır.

## PostgreSQL-Qdrant birebir karsilastirma - 16 Aralik 2026

Ortak deney kosullari:
- Model: CLIP
- Uzaklik: kosinus
- Benzerlik esigi: 0.99
- Komsu sayisi: 10
- Aranabilir goruntu sayisi: 42705
- Bilinen kopyalar haric

| Olcut | PostgreSQL | Qdrant |
|---|---:|---:|
| Aday cift | 34 | 34 |
| Benzersiz goruntu | 66 | 66 |
| Ayni lezyon | 32 | 32 |
| Farkli lezyon | 2 | 2 |
| Tarama suresi (sn) | 29.666 | 52 |

Goruntu kimlikleri sira bagimsiz ciftler halinde
karsilastirilmistir.

- Ortak cift: 34
- Yalnizca PostgreSQL: 0
- Yalnizca Qdrant: 0
- Birebir eslesme: %100
- Maksimum benzerlik farki: 2.0341214745922542e-07
- Ortalama benzerlik farki: 8.941267426454402e-08
- Lezyon siniflandirma farki: 0

Qdrant deney bilgileri:
- Koleksiyon: vakalar_v4
- HNSW m: 16
- ef_construct: 64
- hnsw_ef: varsayilan
- Toplu sorgu boyutu: 256
- Nicemleme durumu: dogrulanmadi

PostgreSQL taramasi bu iki olcumde yaklasik %43
daha kisa surmustur. Indeks, nicemleme ve onbellek
kosullari tamamen esitlenmediginden bu sureler
genel performans ustunlugu olarak yorumlanmamalidir.

DBR-99 kapsaminda iki sistemin aday cift kumeleri
birebir uyumludur. Adaylar kesin kopya olarak
isaretlenmemis ve mevcut kayitlar degistirilmemistir.
Bu sonuc tum gercek kopyalarin bulundugunu kanitlamaz.

Karsilastirma dosyalari:
- kiyaslama/sonuclar/olasi_kopyalar_pgvector_clip_099.csv
- kiyaslama/sonuclar/olasi_kopyalar_qdrant_clip_099.csv

