import pandas as pd

df = pd.read_parquet("veri/ust_veri.parquet")
print(df.shape)
print(df.columns.tolist())
print(df.head())
print(df["veri_seti"].value_counts())
print(df.isna().sum())

for s in ["cinsiyet_kod", "bolge_kod", "teshis_kod"]:
    print(df[s].value_counts(dropna=False))