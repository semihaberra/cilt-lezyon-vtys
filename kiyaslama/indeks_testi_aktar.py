# Olcum sonuclarini Nehir'in indeks_testi (IndeksTesti) tablosunun sutunlarina cevirir.
# Girdi (kiyaslama/sonuclar/): kiyaslama_{model}_holdout_{n}.csv (Qdrant), pgvector_{model}_holdout_{n}.csv,
#                             eszamanlilik_surec_{model}_holdout_{n}.csv (4 ve 16 istemci)
# Cikti: kiyaslama/sonuclar/indeks_testi_aktarim.csv  (test_id yok: tabloda SERIAL)
# Kullanim:
#     python kiyaslama/indeks_testi_aktar.py                 # clip + biomedclip, en yeni n
#     python kiyaslama/indeks_testi_aktar.py clip --n 41639
# Her satir bir senaryonun 3 (ya da daha cok) tekrarinin ORTALAMASIdir. Model (clip/biomedclip) tabloda sutun
# olmadigi icin parametreler JSON'una yazilir. Olculmeyen alan bos (NULL) birakilir, uydurulmaz; sonunda
# hangi NOT NULL sutunun kac satirda bos kaldigi yazdirilir.
# Yukleme (psql'de):  \copy indeks_testi (<asagida yazdirilan sutunlar>) from 'indeks_testi_aktarim.csv' with (format csv, header true)
import argparse
import csv
import glob
import json
import math
import re
import sys
from pathlib import Path

import pandas as pd

SONUC = Path("kiyaslama/sonuclar")
SURUM_PG, SURUM_QDRANT = "A", "B"       # Nehir'le teyit et: indeks_testi.surum degerleri (VARCHAR(10))
EF_CONSTRUCT = 64
KOLONLAR = ["surum", "indeks_turu", "parametreler", "niceleme", "satir_sayisi", "eszamanli_istemci",
            "filtre_seciciligi", "ortalama_ms", "p95_ms", "p99_ms", "sorgu_sn", "recall_10",
            "olusturma_suresi_s", "disk_boyutu_bayt", "bellek_kullanimi_bayt"]
BOS_OLAMAZ = [k for k in KOLONLAR if k not in ("niceleme", "filtre_seciciligi", "bellek_kullanimi_bayt")]
# int8 oversampling varyantlari ayni koleksiyonu kullanir: kurulum suresi ve bellek tek kez olculur
AYNI_KOLEKSIYON = {"qdrant_int8_os2": "qdrant_int8", "qdrant_int8_os3": "qdrant_int8"}
OVERSAMPLING = {"qdrant_int8": 1.0, "qdrant_int8_os2": 2.0, "qdrant_int8_os3": 3.0, "qdrant_int8_disk": 3.0}


def tanim(sistem: str, ef: int, model: str, n: int):
    """(surum, indeks_turu, parametreler, niceleme) -- ef: ef_search ya da ivfflat'ta probes"""
    p = {"model": model, "veri": "lezyon_bazli_holdout"}    # on deneylerden ayirt etmek icin
    if sistem == "pg_tam":
        return SURUM_PG, "TAM_TARAMA", p, None
    if sistem == "pg_ivfflat":
        p.update(lists=max(10, int(round(n ** 0.5))), probes=int(ef))
        return SURUM_PG, "IVFFLAT", p, None
    if sistem.startswith("pg_"):
        m = int(re.search(r"_m(\d+)$", sistem).group(1))
        p.update(m=m, ef_construction=EF_CONSTRUCT, ef_search=int(ef))
        return SURUM_PG, "HNSW", p, ("halfvec (16 bit)" if "halfvec" in sistem else None)
    if sistem.startswith("qdrant"):
        p.update(m=32 if sistem == "qdrant_m32" else 16, ef_construct=EF_CONSTRUCT, hnsw_ef=int(ef))
        niceleme = None
        if sistem.startswith("qdrant_int8"):
            p.update(oversampling=OVERSAMPLING[sistem], rescore=True, orijinal_diskte=sistem.endswith("_disk"))
            niceleme = "INT8 skaler"
        return SURUM_QDRANT, "HNSW", p, niceleme
    raise ValueError(f"taninmayan sistem: {sistem}")


def sayi(x, basamak=None):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return ""
    return round(float(x), basamak) if basamak is not None else int(round(float(x)))


def kurulum_bilgisi(ham: pd.DataFrame) -> dict:
    """sistem -> (olusturma_s, disk_bayt, bellek_bayt): ilk dolu degerler"""
    sonuc = {}
    for s, g in ham.groupby("sistem", sort=False):
        ilk = lambda c: g[c].dropna().iloc[0] if g[c].notna().any() else None
        sonuc[s] = (ilk("olusturma_s"), ilk("disk_bayt"), ilk("bellek_bayt"))
    for s, kaynak in AYNI_KOLEKSIYON.items():
        if s in sonuc and kaynak in sonuc:
            o, d, b = sonuc[s]
            ko, kd, kb = sonuc[kaynak]
            sonuc[s] = (o if o is not None else ko, d if d is not None else kd, b if b is not None else kb)
    return sonuc


def satirlar(model: str, n: int):
    dosyalar = [SONUC / f"kiyaslama_{model}_holdout_{n}.csv", SONUC / f"pgvector_{model}_holdout_{n}.csv"]
    ham = [pd.read_csv(f) for f in dosyalar if f.exists()]
    if not ham:
        sys.exit(f"HATA: {model} icin n={n} sonuc dosyasi yok ({dosyalar[0].name}, {dosyalar[1].name})")
    ham = pd.concat(ham, ignore_index=True)
    kurulum = kurulum_bilgisi(ham)
    cikti = []
    g = ham.groupby(["sistem", "ef_search"], sort=False).agg(
        recall=("recall_at_10", "mean"), ort=("ort_ms", "mean"), p95=("p95_ms", "mean"),
        p99=("p99_ms", "mean"), qps=("sorgu_sn", "mean")).reset_index()
    for r in g.itertuples():
        olus, disk, bellek = kurulum[r.sistem]
        cikti.append(_satir(r.sistem, r.ef_search, model, n, 1, r.ort, r.p95, r.p99, r.qps, r.recall,
                            olus, disk, bellek))
    surec = SONUC / f"eszamanlilik_surec_{model}_holdout_{n}.csv"      # 4 ve 16 istemci (cok surecli)
    if surec.exists():
        e = pd.read_csv(surec)
        e = e[e["istemci"] > 1]
        ge = e.groupby(["sistem", "ef_search", "istemci"], sort=False).agg(
            recall=("recall_at_10", "mean"), ort=("ort_ms", "mean"), p95=("p95_ms", "mean"),
            p99=("p99_ms", "mean"), qps=("sorgu_sn", "mean")).reset_index()
        for r in ge.itertuples():
            olus, disk, bellek = kurulum.get(r.sistem, (None, None, None))
            cikti.append(_satir(r.sistem, r.ef_search, model, n, int(r.istemci), r.ort, r.p95, r.p99, r.qps,
                                r.recall, olus, disk, bellek))
    return cikti


def _satir(sistem, ef, model, n, istemci, ort, p95, p99, qps, recall, olus, disk, bellek):
    surum, tur, par, nic = tanim(sistem, ef, model, n)
    return {"surum": surum, "indeks_turu": tur, "parametreler": json.dumps(par, ensure_ascii=False),
            "niceleme": nic or "", "satir_sayisi": n, "eszamanli_istemci": istemci, "filtre_seciciligi": "",
            "ortalama_ms": sayi(ort, 3), "p95_ms": sayi(p95, 3), "p99_ms": sayi(p99, 3),
            "sorgu_sn": sayi(qps, 3), "recall_10": sayi(recall, 4), "olusturma_suresi_s": sayi(olus, 3),
            "disk_boyutu_bayt": sayi(disk), "bellek_kullanimi_bayt": sayi(bellek),
            "_sistem": sistem}


def en_yeni_n(model: str) -> int:
    ns = [int(m.group(1)) for f in glob.glob(str(SONUC / f"pgvector_{model}_holdout_*.csv"))
          if "kucuk" not in f and (m := re.search(r"_(\d+)\.csv$", f))]
    if not ns:
        sys.exit(f"HATA: {SONUC}/pgvector_{model}_holdout_<n>.csv bulunamadi")
    return max(ns)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("model", nargs="?", choices=["clip", "biomedclip"], help="verilmezse ikisi de")
    a.add_argument("--n", type=int, default=None)
    a.add_argument("--cikti", type=Path, default=SONUC / "indeks_testi_aktarim.csv")
    s = a.parse_args()
    tum = []
    for model in ([s.model] if s.model else ["clip", "biomedclip"]):
        n = s.n or en_yeni_n(model)
        satir = satirlar(model, n)
        print(f"{model}: n={n}, {len(satir)} satir")
        tum += satir
    with open(s.cikti, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=KOLONLAR, extrasaction="ignore")
        w.writeheader()
        w.writerows(tum)
    print(f"\nYazildi: {s.cikti}  ({len(tum)} satir)")
    # NOT NULL sutunlarda bos kalanlar
    bos = {k: sum(1 for r in tum if r[k] == "") for k in BOS_OLAMAZ}
    bos = {k: v for k, v in bos.items() if v}
    if bos:
        print("\nUYARI: tabloda NOT NULL olan sutunlarda bos satirlar (olculmedi, uydurulmadi):")
        for k, v in bos.items():
            sistemler = sorted({r["_sistem"] for r in tum if r[k] == ""})
            print(f"  {k}: {v}/{len(tum)} satir  ({', '.join(sistemler)})")
        print("  -> Nehir'le: bu sutunlar NULL kabul etsin ya da bu satirlar aktarilmasin.")
    print("\npsql:  \\copy indeks_testi (" + ", ".join(KOLONLAR) + ") from '" + s.cikti.name +
          "' with (format csv, header true)")


if __name__ == "__main__":
    main()
