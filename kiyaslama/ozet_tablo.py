# Qdrant ve pgvector CSV'lerini birlestirir: 3 tekrarin ortalamasi, recall >= esik icin en hizli ayar.
# Kullanim:  python kiyaslama/ozet_tablo.py [clip|biomedclip] [esik=0.99]
# Girdi:  kiyaslama/sonuclar/kiyaslama_{model}_holdout_{n}.csv  ve  pgvector_{model}_holdout_{n}.csv
# Cikti:  ekrana tablo + kiyaslama/sonuclar/ozet_{model}_holdout.csv
import glob
import os
import sys

import pandas as pd

SONUC = "kiyaslama/sonuclar"


def yukle(desen):
    dosyalar = sorted(f for f in glob.glob(f"{SONUC}/{desen}") if "kucuk" not in f)
    if not dosyalar:
        sys.exit(f"Dosya yok: {SONUC}/{desen}")
    return dosyalar


def en_yeni_n(model):
    # pgvector olcumunun veri sayisi esas alinir; Qdrant dosyasi AYNI n ile eslestirilir
    # (eski kopya listesiyle yapilmis olcumler, ornegin 41644, karismasin)
    dosyalar = yukle(f"pgvector_{model}_holdout_*.csv")
    return max(int(f.rsplit("_", 1)[1].split(".")[0]) for f in dosyalar)


def main(model, esik):
    n = en_yeni_n(model)
    qd, pd_ = f"{SONUC}/kiyaslama_{model}_holdout_{n}.csv", f"{SONUC}/pgvector_{model}_holdout_{n}.csv"
    for f in (qd, pd_):
        if not os.path.exists(f):
            sys.exit(f"Dosya yok: {f}")
    print(f"Kullanilan dosyalar (n={n}):\n  {qd}\n  {pd_}")
    q, p = pd.read_csv(qd), pd.read_csv(pd_)
    tum = pd.concat([q, p], ignore_index=True)
    g = (tum.groupby(["sistem", "ef_search"], sort=False)
         .agg(n=("n", "first"), recall=("recall_at_10", "mean"), ort_ms=("ort_ms", "mean"),
              p95_ms=("p95_ms", "mean"), sorgu_sn=("sorgu_sn", "mean"),
              kurulum_s=("olusturma_s", "max"), disk_mb=("disk_bayt", "max"))
         .reset_index())
    g["disk_mb"] = (g["disk_mb"] / 1e6).round(1)
    g[["recall"]] = g[["recall"]].round(3)
    g[["ort_ms", "p95_ms", "sorgu_sn", "kurulum_s"]] = g[["ort_ms", "p95_ms", "sorgu_sn",
                                                          "kurulum_s"]].round(1)
    g.to_csv(f"{SONUC}/ozet_{model}_holdout.csv", index=False, encoding="utf-8")
    pd.set_option("display.width", 200, "display.max_rows", 500)
    print(f"\n== {model}: tum ayarlar (3 tekrar ortalamasi) ==")
    print(g.to_string(index=False))
    print(f"\n== {model}: recall >= {esik} saglayan en hizli ayar (sistem basina) ==")
    iyi = g[g["recall"] >= esik].sort_values("ort_ms").groupby("sistem", sort=False).head(1)
    print(iyi.sort_values("ort_ms")[["sistem", "ef_search", "recall", "ort_ms", "p95_ms",
                                     "sorgu_sn", "disk_mb"]].to_string(index=False))
    eszamanlilik_ozeti(model, n)
    surec_ozeti(model, n)


def eszamanlilik_ozeti(model, n):
    # Qdrant (eszamanlilik.py) ve pgvector (pgvector_eszamanli.py) ayni tabloda
    dosyalar = [f"{SONUC}/eszamanlilik_{model}_holdout_{n}.csv",
                f"{SONUC}/pgvector_eszamanlilik_{model}_holdout_{n}.csv"]
    var = [f for f in dosyalar if os.path.exists(f)]
    if len(var) < 2:
        print(f"\n(Eszamanlilik: {model} icin iki dosya da gerekli, eksik: "
              f"{[os.path.basename(f) for f in dosyalar if f not in var]})")
        return
    e = pd.concat([pd.read_csv(f) for f in var], ignore_index=True)
    g = (e.groupby(["sistem", "ef_search", "istemci"], sort=False)
         .agg(recall=("recall_at_10", "mean"), sorgu_sn=("sorgu_sn", "mean"), ort_ms=("ort_ms", "mean"),
              p95_ms=("p95_ms", "mean"), p99_ms=("p99_ms", "mean")).round(3).reset_index())
    g.to_csv(f"{SONUC}/ozet_eszamanlilik_{model}_holdout.csv", index=False, encoding="utf-8")
    print(f"\n== {model}: eszamanlilik (3 tekrar ortalamasi) ==")
    print(g.to_string(index=False))


def surec_ozeti(model, n):
    # Cok surecli istemci (eszamanli_surec.py): Qdrant ve pgvector tek dosyada, sunucu CPU'su ile
    f = f"{SONUC}/eszamanlilik_surec_{model}_holdout_{n}.csv"
    if not os.path.exists(f):
        print(f"\n(Cok surecli eszamanlilik yok: {os.path.basename(f)})")
        return
    e = pd.read_csv(f)
    g = (e.groupby(["sistem", "ef_search", "istemci"], sort=False)
         .agg(recall=("recall_at_10", "mean"), sorgu_sn=("sorgu_sn", "mean"), ort_ms=("ort_ms", "mean"),
              p95_ms=("p95_ms", "mean"), p99_ms=("p99_ms", "mean"),
              cpu_tepe=("sunucu_cpu_tepe_yuzde", "max"), cpu_ort=("sunucu_cpu_ort_yuzde", "mean")).round(3).reset_index())
    g.to_csv(f"{SONUC}/ozet_eszamanlilik_surec_{model}_holdout.csv", index=False, encoding="utf-8")
    print(f"\n== {model}: COK SURECLI eszamanlilik (3 tekrar ortalamasi; cpu: sunucu kapsayicisi, %400 = 4 CPU) ==")
    print(g.to_string(index=False))


if __name__ == "__main__":
    a = [x for x in sys.argv[1:]]
    main(a[0] if a else "clip", float(a[1]) if len(a) > 1 else 0.99)
