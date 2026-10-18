# Recall - sorgu/sn egrisi ve gecikme grafigi (CSV'den)
import glob
import pandas as pd
import matplotlib.pyplot as plt

dosyalar = glob.glob("kiyaslama/sonuclar/*.csv")
df = pd.concat([pd.read_csv(d) for d in dosyalar], ignore_index=True)

N = 100_000
VERI = "rastgele_yer_tutucu"   # gercek vektorlerle yeniden olcunce "clip" yazilacak
df = df[(df["n"] == N) & (df["veri"] == VERI)]

# 3 tekrarin ortalamasi
ozet = df.groupby(["sistem", "ef_search"], as_index=False).mean(numeric_only=True)

# Grafik 1: recall - sorgu/sn
plt.figure(figsize=(6, 4.5))
for sistem, g in ozet.groupby("sistem"):
    g = g.sort_values("ef_search")
    plt.plot(g["recall_at_10"], g["sorgu_sn"], marker="o", label=sistem)
    for _, s in g.iterrows():
        plt.annotate(f"ef={int(s['ef_search'])}", (s["recall_at_10"], s["sorgu_sn"]),
                     textcoords="offset points", xytext=(5, 5), fontsize=8)
plt.xlabel("recall@10")
plt.ylabel("sorgu/sn")
plt.title(f"Recall - sorgu/sn ({N:,} vektor, {VERI})")
plt.grid(alpha=0.3)
plt.legend()
plt.tight_layout()
plt.savefig("kiyaslama/sonuclar/recall_sorgu_sn.png", dpi=150)

# Grafik 2: gecikme (ortalama ve p95)
plt.figure(figsize=(6, 4.5))
for sistem, g in ozet.groupby("sistem"):
    g = g.sort_values("ef_search")
    plt.plot(g["ef_search"], g["ort_ms"], marker="o", label=f"{sistem} ortalama")
    plt.plot(g["ef_search"], g["p95_ms"], marker="s", linestyle="--", label=f"{sistem} p95")
plt.xlabel("ef_search")
plt.ylabel("gecikme (ms)")
plt.title(f"Gecikme ({N:,} vektor, {VERI})")
plt.grid(alpha=0.3)
plt.legend()
plt.tight_layout()
plt.savefig("kiyaslama/sonuclar/gecikme.png", dpi=150)

print("Grafikler kaydedildi: kiyaslama/sonuclar/")