import pandas as pd
from pathlib import Path

dosya_yolu = input("CSV veya ZIP dosyasinin yolunu gir: ")
dosya_yolu = dosya_yolu.strip().strip('"')

if not Path(dosya_yolu).is_file():
    print("HATA: Dosya bulunamadi!")
    raise SystemExit

veri = pd.read_csv(dosya_yolu)

print("\n--- GENEL BILGILER ---")
print("Toplam kayit:", len(veri))
print("Sutun sayisi:", len(veri.columns))

print("\n--- SUTUN ISIMLERI ---")
print(veri.columns.tolist())

print("\n--- EKSIK DEGERLER ---")
print(veri.isnull().sum())

print("\n--- TEKRARLAYAN GORUNTU KIMLIKLERI ---")
print(veri["image_name"].duplicated().sum())

print("\n--- GECERSIZ YASLAR ---")
gecersiz_yas = veri[
    (veri["age_approx"] < 0) |
    (veri["age_approx"] > 120)
]
print("Gecersiz yas sayisi:", len(gecersiz_yas))

print("\n--- CINSIYET DAGILIMI ---")
print(veri["sex"].value_counts(dropna=False))

print("\n--- TESHIS DAGILIMI ---")
print(veri["diagnosis"].value_counts(dropna=False))

print("\n--- LEZYON KIMLIGI KONTROLU ---")
if "lesion_id" in veri.columns:
    print("lesion_id sutunu mevcut.")
else:
    print("UYARI: lesion_id sutunu bulunamadi.")
