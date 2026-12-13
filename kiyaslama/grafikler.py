# Rapor sekilleri: kiyaslama/sonuclar/ozet_*.csv dosyalarindan (ozet_tablo.py ciktisi) PNG uretir.
# Kullanim:   python kiyaslama/grafikler.py [clip|biomedclip]
#   --girdi  kiyaslama/sonuclar     (ozet_*.csv klasoru)
#   --cikti  kiyaslama/sekiller     (PNG klasoru)
# Uretilenler (A4 metin genisligi, 6,3 inc, 300 dpi):
#   dogruluk_gecikme_<model>.png   recall@10 - ortalama gecikme (a: sistemler, b: m degeri etkisi)
#   boyut_kurulum_<model>.png      indeks+veri disk boyutu ve kurulum suresi
#   eszamanlilik_clip.png          1/4/16 istemcide sorgu/sn ve p95 gecikme (yalniz ozet_eszamanlilik_surec_clip... varsa)
import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, MultipleLocator
import pandas as pd

GENISLIK = 6.3                      # inc, A4 metin genisligi
BOYUTLAR = (9, 8, 7)                # baslik/eksen etiketi, aciklama, tik etiketi (pt)

# sistem -> (gosterilen ad, renk, cizgi, isaret)
STIL = {
    "qdrant":              ("Qdrant HNSW (m=16)", "#0b3d91", "-", "o"),
    "qdrant_int8_os3":     ("Qdrant INT8 (oversampling ×3)", "#3d85c6", "--", "s"),
    "qdrant_m32":          ("Qdrant HNSW m=32", "#4a90d0", "--", "D"),
    "pg_hnsw_m16":         ("pgvector HNSW (m=16)", "#b34a00", "-", "o"),
    "pg_hnsw_m8":          ("pgvector HNSW m=8", "#d27a1f", ":", "^"),
    "pg_hnsw_m32":         ("pgvector HNSW m=32", "#8c6d00", "-.", "D"),
    "pg_halfvec_hnsw_m16": ("pgvector halfvec HNSW", "#7b3f98", "-.", "v"),
    "pg_ivfflat":          ("pgvector IVFFlat", "#555555", "--", "P"),
    "pg_tam":              ("pgvector tam tarama", "#999999", "-", "o"),
}


def tr(x, basamak=None):
    """Ondalik virgul: 0.997 -> 0,997"""
    s = f"{x:g}" if basamak is None else f"{x:.{basamak}f}"
    return s.replace(".", ",")


def stil_ayarla():
    plt.rcParams.update({
        "figure.dpi": 100, "savefig.dpi": 300, "savefig.bbox": "tight",
        "font.size": BOYUTLAR[0], "axes.labelsize": BOYUTLAR[0], "axes.titlesize": BOYUTLAR[0],
        "axes.titleweight": "regular", "axes.titlelocation": "left",
        "legend.fontsize": BOYUTLAR[1], "legend.frameon": False,
        "xtick.labelsize": BOYUTLAR[2], "ytick.labelsize": BOYUTLAR[2],
        "axes.spines.top": False, "axes.spines.right": False,
        "xtick.direction": "out", "ytick.direction": "out",
        "axes.linewidth": 0.8, "lines.linewidth": 1.4, "lines.markersize": 4.5,
        "pdf.fonttype": 42, "ps.fonttype": 42,
    })


def harf(ax, h):
    ax.text(-0.16, 1.04, h, transform=ax.transAxes, fontsize=BOYUTLAR[0] + 1, fontweight="bold",
            va="bottom", ha="left")


def oku(yol: Path, gerekli: set) -> pd.DataFrame:
    if not yol.exists():
        sys.exit(f"HATA: {yol} yok. Once: python kiyaslama/ozet_tablo.py <model>")
    df = pd.read_csv(yol)
    eksik = gerekli - set(df.columns)
    if eksik:
        sys.exit(f"HATA: {yol} dosyasinda sutun yok: {sorted(eksik)}. Var olanlar: {list(df.columns)}")
    return df


def dogruluk_gecikme(df: pd.DataFrame, model: str):
    """recall@10 (x) - ortalama gecikme (y); her nokta bir ef_search / probes degeri."""
    fig, eksenler = plt.subplots(1, 2, figsize=(5.9, 2.6), sharey=True)
    paneller = [
        ("Sistemler karşılaştırması", ["qdrant", "qdrant_int8_os3", "pg_hnsw_m16", "pg_halfvec_hnsw_m16", "pg_ivfflat"]),
        ("HNSW'de m değerinin etkisi", ["qdrant", "qdrant_m32", "pg_hnsw_m8", "pg_hnsw_m16", "pg_hnsw_m32"]),
    ]
    ust = 0.0
    for ax, harf_, (baslik, sistemler) in zip(eksenler, "ab", paneller):
        for s in sistemler:
            d = df[df["sistem"] == s].sort_values("ef_search")
            if d.empty:
                continue
            ad, renk, cizgi, isaret = STIL[s]
            ax.plot(d["recall"], d["ort_ms"], color=renk, ls=cizgi, marker=isaret, label=ad)
            ust = max(ust, d["ort_ms"].max())
        ax.set_xlim(0.90, 1.002)             # recall'i bunun altinda kalan noktalar (IVFFlat probes<=5 vb.) eksen disinda
        ax.xaxis.set_major_locator(MultipleLocator(0.02))
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: tr(v, 2)))
        ax.set_xlabel("recall@10")
        ax.set_title(baslik)
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.24), handlelength=2.4)   # veriyle cakismasin: eksenin altinda
        harf(ax, harf_)
    eksenler[0].set_ylabel("Ortalama gecikme (ms)")
    eksenler[0].set_ylim(0, ust * 1.07)          # sharey: iki panel ayni sinirda
    fig.subplots_adjust(wspace=0.10)
    return fig


def boyut_kurulum(df: pd.DataFrame, model: str):
    ilk = df.sort_values("ef_search").groupby("sistem", as_index=False).first()
    # oversampling varyantlari int8 ile ayni koleksiyonu kullanir: kurulum suresi tek kez olculur
    int8 = ilk.loc[ilk["sistem"] == "qdrant_int8", "kurulum_s"]
    if len(int8):
        ilk.loc[(ilk["sistem"] == "qdrant_int8_os3") & ilk["kurulum_s"].isna(), "kurulum_s"] = int8.iloc[0]
    sirali = [s for s in ["pg_halfvec_hnsw_m16", "pg_tam", "pg_hnsw_m16", "pg_ivfflat", "qdrant", "qdrant_int8_os3"]
              if s in set(ilk["sistem"])]
    ilk = ilk.set_index("sistem").loc[sirali]
    fig, eksenler = plt.subplots(1, 2, figsize=(5.4, 2.3), sharey=True)
    y = list(range(len(sirali)))[::-1]
    renkler = [STIL[s][1] for s in sirali]
    adlar = [STIL[s][0] for s in sirali]
    for ax, sutun, etiket, harf_ in [(eksenler[0], "disk_mb", "Diskte kapladığı yer (MB)", "a"),
                                      (eksenler[1], "kurulum_s", "Yükleme ve indeks kurulumu (s)", "b")]:
        deger = ilk[sutun]
        for yi, s, v, r in zip(y, sirali, deger, renkler):
            if pd.isna(v):
                ax.text(0.03, yi, "ayrı ölçülmedi", va="center", ha="left", fontsize=BOYUTLAR[2], color="#6B6B6B",
                        transform=ax.get_yaxis_transform())
            else:
                ax.barh(yi, v, color=r, height=0.62)
        ax.set_xlabel(etiket)
        ax.set_yticks(y)
        ax.set_yticklabels(adlar)
        ax.margins(x=0.04)
        harf(ax, harf_)
    fig.subplots_adjust(wspace=0.08)
    return fig


CONC = [  # (sistem, ef_search, gosterilen ad, renk, cizgi, isaret)
    ("qdrant", 128, "Qdrant HNSW ef=128", "#0b3d91", "-", "o"),
    ("qdrant_int8_os3", 128, "Qdrant INT8 ×3 ef=128", "#3d85c6", "--", "s"),
    ("pg_hnsw_m16", 128, "pgvector HNSW ef=128", "#b34a00", "-", "o"),
    ("pg_hnsw_m16", 40, "pgvector HNSW ef=40", "#b34a00", "--", "^"),
    ("pg_halfvec_hnsw_m16", 128, "pgvector halfvec ef=128", "#7b3f98", "-.", "v"),
]


def eszamanlilik(df: pd.DataFrame):
    fig, eksenler = plt.subplots(1, 2, figsize=(5.9, 3.3))
    for sistem, ef, ad, renk, cizgi, isaret in CONC:
        d = df[(df["sistem"] == sistem) & (df["ef_search"] == ef)].sort_values("istemci")
        if d.empty:
            continue
        r = d["recall"].iloc[0]
        etiket = f"{ad} (recall {tr(r, 3)})"
        for ax, sutun in zip(eksenler, ["sorgu_sn", "p95_ms"]):
            ax.plot(d["istemci"], d[sutun], color=renk, ls=cizgi, marker=isaret, label=etiket)
    for ax, etiket, harf_ in zip(eksenler, ["Saniyedeki sorgu sayısı", "p95 gecikme (ms)"], "ab"):
        ax.set_xscale("log", base=2)
        ax.set_xticks([1, 4, 16])
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{int(v)}"))
        ax.xaxis.set_minor_locator(plt.NullLocator())
        ax.set_xlabel("Eşzamanlı istemci sayısı")
        ax.set_ylabel(etiket)
        ax.set_ylim(0, None)
        ax.margins(x=0.06, y=0.06)
        harf(ax, harf_)
    # tek aciklama, iki panelin altinda
    tutamac, ad = eksenler[0].get_legend_handles_labels()
    fig.subplots_adjust(wspace=0.32, bottom=0.34)
    fig.legend(tutamac, ad, loc="lower center", bbox_to_anchor=(0.5, 0.0), ncol=2, handlelength=2.4)
    return fig


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("model", nargs="?", default="clip", choices=["clip", "biomedclip"])
    p.add_argument("--girdi", type=Path, default=Path("kiyaslama/sonuclar"))
    p.add_argument("--cikti", type=Path, default=Path("kiyaslama/sekiller"))
    a = p.parse_args()
    stil_ayarla()
    a.cikti.mkdir(parents=True, exist_ok=True)

    df = oku(a.girdi / f"ozet_{a.model}_holdout.csv",
             {"sistem", "ef_search", "recall", "ort_ms", "disk_mb", "kurulum_s"})
    uretilen = []
    for ad, fig in [(f"dogruluk_gecikme_{a.model}", dogruluk_gecikme(df, a.model)),
                    (f"boyut_kurulum_{a.model}", boyut_kurulum(df, a.model))]:
        yol = a.cikti / f"{ad}.png"
        fig.savefig(yol)
        plt.close(fig)
        uretilen.append(yol)

    conc = a.girdi / f"ozet_eszamanlilik_surec_{a.model}_holdout.csv"
    if conc.exists():
        dc = oku(conc, {"sistem", "ef_search", "istemci", "recall", "sorgu_sn", "p95_ms"})
        fig = eszamanlilik(dc)
        yol = a.cikti / f"eszamanlilik_{a.model}.png"
        fig.savefig(yol)
        plt.close(fig)
        uretilen.append(yol)
    else:
        print(f"Not: {conc.name} yok, eszamanlilik sekli atlandi.")
    print("Uretildi:", *map(str, uretilen), sep="\n  ")


if __name__ == "__main__":
    main()
