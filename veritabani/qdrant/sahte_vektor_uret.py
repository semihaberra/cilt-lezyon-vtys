# Gecici: Semiha'nin dosya bicimini taklit eden sahte vektorler (sabit tohum, NFR-26)
import os
import numpy as np
import pandas as pd

CIKTI = "veri/sahte"
os.makedirs(CIKTI, exist_ok=True)

df = pd.read_parquet("veri/ust_veri.parquet", columns=["goruntu_id"])
n = len(df)
rng = np.random.default_rng(42)


def sahte(n):
    v = rng.normal(size=(n, 512)).astype("float32")
    return v / np.linalg.norm(v, axis=1, keepdims=True)


np.save(f"{CIKTI}/vektorler_clip.npy", sahte(n))
np.save(f"{CIKTI}/vektorler_biomedclip.npy", sahte(n))
df.to_csv(f"{CIKTI}/kimlikler.csv", index=False)
print("Satir:", n, "-> klasor:", CIKTI)