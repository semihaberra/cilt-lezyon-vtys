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
