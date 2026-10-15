"""ISIC 2020 üst verisini görüntü dosyalarıyla eşleştirir ve veri/ust_veri.parquet dosyasını üretir.

Çalıştırma (proje klasöründen):  python -m goruntu_isleme.veri_hazirla
"""
from pathlib import Path

import pandas as pd

from goruntu_isleme.sozlukler import teshis_tr, bolge_tr, cinsiyet_tr

VERI = Path("veri")
GORUNTU = VERI / "isic512" / "train"

ust = pd.read_csv(VERI / "ISIC_2020_Training_GroundTruth_v2.csv")
dosyalar = {p.stem for p in GORUNTU.glob("*.jpg")}

# Eşleştirme: her satırın görüntü dosyası var mı?
ust["dosya_var"] = ust["image_name"].isin(dosyalar)

# Türkçe gösterim adları; orijinal sütunlar değişmez, boş değerler boş (NULL) kalır
ust["teshis"] = ust["diagnosis"].map(teshis_tr)
ust["bolge"] = ust["anatom_site_general_challenge"].map(bolge_tr)
ust["cinsiyet"] = ust["sex"].map(cinsiyet_tr)

# Kontroller
print("Toplam satır          :", len(ust))                                  # 33126 olmalı
print("Dosyası olmayan satır :", (~ust["dosya_var"]).sum())                 # 0 olmalı
print("Satırı olmayan dosya  :", len(dosyalar - set(ust["image_name"])))    # 0 olmalı
for ing, tr in [("diagnosis", "teshis"), ("anatom_site_general_challenge", "bolge"), ("sex", "cinsiyet")]:
    cevrilemeyen = ust.loc[ust[ing].notna() & ust[tr].isna(), ing].unique()
    print(f"Çevrilemeyen {ing:30}:", list(cevrilemeyen))                   # hepsi [] olmalı

ust.to_parquet(VERI / "ust_veri.parquet", index=False)
print("Kaydedildi:", VERI / "ust_veri.parquet")