# Kiyaslama sonuclarini Dilara'nin indeks_testi sutunlariyla disa aktarir
import csv
import json
import statistics
from collections import defaultdict

GIRIS = "kiyaslama/sonuclar/kiyaslama_clip_100000.csv"
CIKIS = "kiyaslama/sonuclar/indeks_testi_ornek.csv"
SURUM = "qdrant"   # DIKKAT: Nehir'in indeks_testi.surum degerleriyle eslestirilecek
SUTUNLAR = ["surum", "indeks_turu", "parametreler", "niceleme", "satir_sayisi",
            "eszamanli_istemci", "filtre_seciciligi", "ortalama_ms", "p95_ms",
            "p99_ms", "sorgu_sn", "recall_10", "olusturma_suresi_s",
            "disk_boyutu_bayt", "bellek_kullanimi_bayt"]

gruplar = defaultdict(list)
with open(GIRIS, encoding="utf-8") as f:
    for r in csv.DictReader(f):
        gruplar[(r["sistem"], int(r["ef_search"]))].append(r)


def ort(satirlar, alan):
    return round(statistics.mean(float(r[alan]) for r in satirlar), 3)


with open(CIKIS, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(SUTUNLAR)
    for (sistem, ef), s in sorted(gruplar.items()):
        ilk = s[0]
        w.writerow([
            SURUM, "hnsw",
            json.dumps({"m": 16, "ef_construct": 64, "ef_search": ef}),
            "int8" if sistem == "qdrant_int8" else "yok",
            ilk["n"], 1, "",                       # eszamanli=1, filtre olculmedi
            ort(s, "ort_ms"), ort(s, "p95_ms"), ort(s, "p99_ms"),
            ort(s, "sorgu_sn"), ort(s, "recall_at_10"),
            ilk["olusturma_s"], ilk["disk_bayt"], ilk["bellek_bayt"]])
print("Yazildi:", CIKIS, "|", len(gruplar), "satir")