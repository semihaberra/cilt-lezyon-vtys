# NFR-26, NFR-33, DBR-124: eszamanli istemci (1/4/16) ve soguk baslangic olcumu
# Kullanim:  python kiyaslama/eszamanlilik.py esz [clip|biomedclip]     (varsayilan)
#            python kiyaslama/eszamanlilik.py soguk [clip|biomedclip]
# On kosul: ilgili model icin `python kiyaslama/calistir.py gercek[_biomedclip]` calismis olmali.
import csv
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np
from qdrant_client import QdrantClient, models as m

import calistir as k           # ayni klasorde: veri hazirlama ve koleksiyon adlari ortak

SISTEMLER = ("qdrant", "qdrant_int8_os3")
EF = 128
ESZAMANLILIK = (1, 4, 16)
TEKRAR = 3
ISINMA = 200
KONTEYNER = "vtys_qdrant"
BASLIK_ESZ = ["sistem", "veri", "n", "ef_search", "istemci", "tekrar", "recall_at_10",
              "sorgu_sn", "ort_ms", "p50_ms", "p95_ms", "p99_ms"]
BASLIK_SOGUK = ["sistem", "veri", "n", "ef_search", "tekrar", "ilk_sorgu_ms",
                "ilk10_ort_ms", "ilk100_ort_ms", "sonraki_ort_ms", "sonraki_p95_ms",
                "acilis_s"]


def yeni_istemci():
    return QdrantClient(url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"),
                        api_key=os.getenv("QDRANT_ANAHTAR"), timeout=60,
                        limits=httpx.Limits(max_connections=64, max_keepalive_connections=64))


def arama_ayari(sistem, ef):
    if sistem.startswith("qdrant_int8"):
        return m.SearchParams(hnsw_ef=ef, quantization=m.QuantizationSearchParams(
            rescore=True, oversampling=k.OVERSAMPLING.get(sistem)))
    return m.SearchParams(hnsw_ef=ef)


def sorgula(c, ad, q, ayar):
    t0 = time.perf_counter()
    r = c.query_points(ad, query=q.tolist(), limit=k.K, search_params=ayar)
    return (time.perf_counter() - t0) * 1000, {p.id for p in r.points}


def recall(sonuclar, dogru):
    return float(np.mean([len(ids & set(dg[:k.K].tolist())) / k.K
                          for (_, ids), dg in zip(sonuclar, dogru)]))


def eszamanli_olc(c, ad, sorgu, dogru, ayar, es):
    with ThreadPoolExecutor(es) as ex:
        t0 = time.perf_counter()
        sonuc = list(ex.map(lambda q: sorgula(c, ad, q, ayar), sorgu))
        sure = time.perf_counter() - t0
    ms = np.array([s[0] for s in sonuc])
    return (recall(sonuc, dogru), len(sorgu) / sure, float(ms.mean()),
            float(np.percentile(ms, 50)), float(np.percentile(ms, 95)),
            float(np.percentile(ms, 99)))


def eszamanlilik_calistir(veri, sorgu, dogru, yol):
    yeni = not os.path.exists(yol)
    with open(yol, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if yeni:
            w.writerow(BASLIK_ESZ)
        c = yeni_istemci()
        for sistem in SISTEMLER:
            ad, _ = k.koleksiyon_hazirla(sistem, veri)
            ayar = arama_ayari(sistem, EF)
            for q in sorgu[:ISINMA]:
                c.query_points(ad, query=q.tolist(), limit=k.K, search_params=ayar)
            for es in ESZAMANLILIK:
                for t in range(1, TEKRAR + 1):
                    rec, qps, ort, p50, p95, p99 = eszamanli_olc(c, ad, sorgu, dogru, ayar, es)
                    w.writerow([sistem, k.VERI, len(veri), EF, es, t, round(rec, 4),
                                round(qps, 1), round(ort, 2), round(p50, 2),
                                round(p95, 2), round(p99, 2)])
                    f.flush()
                    print(f"{sistem:16s} istemci={es:2d} tekrar={t}  recall={rec:.3f}  "
                          f"sorgu/sn={qps:6.0f}  ort={ort:5.1f}  p95={p95:5.1f}  p99={p99:5.1f} ms")
    print("CSV:", os.path.abspath(yol))


def yeniden_baslat_ve_bekle(ad):
    # Qdrant sureci yeniden baslar; koleksiyon hazir (GREEN) olana kadar bekler
    t0 = time.perf_counter()
    r = subprocess.run(["docker", "restart", KONTEYNER], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"HATA: docker restart {KONTEYNER} basarisiz: {r.stderr.strip()}")
    while time.perf_counter() - t0 < 300:
        try:
            c = yeni_istemci()
            if c.get_collection(ad).status == m.CollectionStatus.GREEN:
                return c, time.perf_counter() - t0
        except Exception:
            pass
        time.sleep(1)
    sys.exit("HATA: Qdrant 300 sn icinde hazir olmadi")


def soguk_calistir(veri, sorgu, yol):
    yeni = not os.path.exists(yol)
    with open(yol, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if yeni:
            w.writerow(BASLIK_SOGUK)
        for sistem in SISTEMLER:
            ad, _ = k.koleksiyon_hazirla(sistem, veri)
            ayar = arama_ayari(sistem, EF)
            for t in range(1, TEKRAR + 1):
                c, acilis = yeniden_baslat_ve_bekle(ad)   # surec soguk; OS onbellegi sicak kalir
                ms = np.array([sorgula(c, ad, q, ayar)[0] for q in sorgu])
                son = ms[100:] if len(ms) > 100 else ms      # ilk 100 sorgudan sonrasi (sicak)
                w.writerow([sistem, k.VERI, len(veri), EF, t, round(ms[0], 2),
                            round(ms[:10].mean(), 2), round(ms[:100].mean(), 2),
                            round(son.mean(), 2), round(np.percentile(son, 95), 2),
                            round(acilis, 1)])
                f.flush()
                print(f"{sistem:16s} tekrar={t}  ilk={ms[0]:6.1f}  ilk10={ms[:10].mean():5.1f}  "
                      f"ilk100={ms[:100].mean():5.1f}  sonraki={son.mean():5.1f} ms  "
                      f"(acilis {acilis:.0f} sn)")
    print("CSV:", os.path.abspath(yol))


if __name__ == "__main__":
    arg = [a for a in sys.argv[1:] if a in ("esz", "soguk")] or ["esz"]
    model = ([a for a in sys.argv[1:] if a in k.MODELLER] or ["clip"])[0]
    k.VERI = f"{model}_holdout"
    veri, sorgu, dogru = k.veri_hazirla("gercek" if model == "clip" else f"gercek_{model}")
    os.makedirs(k.SONUC, exist_ok=True)
    if "esz" in arg:
        eszamanlilik_calistir(veri, sorgu, dogru,
                              f"{k.SONUC}/eszamanlilik_{k.VERI}_{len(veri)}.csv")
    else:
        soguk_calistir(veri, sorgu, f"{k.SONUC}/soguk_{k.VERI}_{len(veri)}.csv")
