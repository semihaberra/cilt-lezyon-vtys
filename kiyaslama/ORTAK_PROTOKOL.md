# pgvector – Qdrant ortak kıyaslama protokolü

Amaç: iki sistemi aynı veri, aynı sorgu ve aynı doğru cevaplarla, aynı makinede ölçmek.

## Veri ve sorgu (ortak)
- Kaynak: `veri/vektorler/` (CLIP ve BiomedCLIP, 512 boyut, kosinüs), kopyalar `goruntu_isleme/kopyalar.csv`'ye göre çıkarılır (436 kopya, 42.705 aranabilir görüntü).
- Lezyon bazlı hold-out: tohum 42, 1000 farklı sorgu lezyonu. Sorgu lezyonlarının TÜM görüntüleri veriden çıkarılır (veride 41.639 vektör kalır). Sorgunun kendisi ya da aynı lezyondan kardeşi sonuçlara giremez.
- Doğru cevap: veritabanından bağımsız kaba kuvvet (en yakın 100), ölçüt recall@10.
- Dizilerin üretildiği kod: `kiyaslama/calistir.py` (`holdout_hazirla`). İki taraf da aynı diziyi kullanır.

## Ölçüm kuralı
- 50 sorgu ısınma, ardından 1000 sorgu, her ayar 3 tekrar. Ortalama, p95, p99 gecikme (istemci tarafı, ms) ve sorgu/sn raporlanır.
- İstemci aynı makinede, tek bağlantı, yerel ağ (127.0.0.1). Ölçüm sırasında başka ağır iş çalışmaz.
- Docker kaynak sınırları iki kapsayıcıda aynı (compose dosyasındaki 4 CPU, 6 GB).
- PostgreSQL: indeksli sistemlerde `enable_seqscan = off` (ölçülen şey indeks), tam taramada kapalı değil. `shared_buffers`, `work_mem` vb. çıktının başında yazdırılır; iki tarafın belleği karşılaştırılırken bu değerler raporlanır.
- Disk: tablo + indeks toplamı (`pg_total_relation_size`); Qdrant'ta koleksiyon klasörü.
- Kurulum süresi: PostgreSQL'de COPY + tablo + indeks; Qdrant'ta yükleme + indeksleme.

## Ortak parametreler
- HNSW: m = 16, ef_construction = 64 (iki sistemde de ortak başlangıç). Ek: m = 8 ve m = 32.
- Arama: ef_search = 16, 40, 128, 256.
- Ek denemeler (her sistemin kendi seçenekleri): pgvector halfvec, IVFFlat (lists ≈ √N, probes 1–40); Qdrant INT8 niceleme + oversampling, orijinallerin diskte tutulması.

## Çalıştırma
- Qdrant: `python kiyaslama/calistir.py gercek` (+ `gercek_biomedclip`), `eszamanlilik.py`.
- pgvector: `python kiyaslama/pgvector_olc.py clip` (+ `biomedclip`). Çıktı: `kiyaslama/sonuclar/pgvector_*.csv`, sütunlar Qdrant CSV'siyle aynı (`ef_search` sütunu IVFFlat'ta probes).

## Sonuçların tabloya aktarılması
- Her CSV satırı bir ölçümdür. `indeks_testi` / IndeksTesti tablosuna yazılacak alanlar: sistem, indeks tipi, parametreler, recall@10, ort/p95/p99 ms, sorgu/sn, kurulum süresi, disk bayt, veri sayısı. Aktarım betiği tablo sütunları netleşince yazılacak.

## Dikkat
- Sorgu görüntüsü veride kalırsa (kendini bulur) recall şişer. Hold-out bu yüzden zorunlu.
- Hold-out'suz ön denemeler (20 örnek) raporda "ön deneme" diye ayrı anılır.
