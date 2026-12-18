"""DBR-45 / FR-10: Kopya görüntülerin tek listesi.

ISIC'in resmi kopya listesi (425 çift) ile kendi taramamızda bulunan ek
kopyaları (goruntu_isleme/ek_kopyalar.csv) birleştirir ve yükleme kodlarının
(PostgreSQL, Qdrant) okuyacağı tek dosyayı üretir: goruntu_isleme/kopyalar.csv

Kural: her çiftte image_name_1 asıl, image_name_2 kopya sayılır.
Asıl sayılan bir görüntü başka bir çiftte kopya olarak geçiyorsa (kopya zinciri)
hata verilir ve kopyalar.csv yazılmaz.

Kullanım (proje kök klasöründen):
    python goruntu_isleme/kopya_listesi.py
"""
from pathlib import Path

import pandas as pd

KLASOR = Path(__file__).resolve().parent
KOK = KLASOR.parent
ISIC_LISTE = KOK / "veri" / "ISIC_2020_Training_Duplicates.csv"
ISIC_ETIKET = KOK / "veri" / "ISIC_2020_Training_GroundTruth_v2.csv"
EK_LISTE = KLASOR / "ek_kopyalar.csv"
CIKTI = KLASOR / "kopyalar.csv"


def cift_oku(yol, kaynak):
    df = pd.read_csv(yol, usecols=["image_name_1", "image_name_2"])
    df = df.apply(lambda s: s.str.strip().str.replace(".jpg", "", regex=False))
    df["kaynak"] = kaynak
    return df


def main():
    isic = cift_oku(ISIC_LISTE, "isic_listesi")
    ek = cift_oku(EK_LISTE, "vektor_taramasi")
    ciftler = pd.concat([isic, ek], ignore_index=True)

    # Aynı çift iki listede de varsa bir kez sayılsın
    ciftler = ciftler.drop_duplicates(subset=["image_name_1", "image_name_2"])

    kopyalar = ciftler.rename(columns={"image_name_2": "goruntu_id",
                                       "image_name_1": "asil_id"})
    kopyalar = kopyalar[["goruntu_id", "asil_id", "kaynak"]]

    # Bir görüntü birden fazla çiftte kopya olarak geçerse ilki tutulur
    kopyalar = kopyalar.drop_duplicates(subset="goruntu_id", keep="first")

    # Zincir kontrolü: asıl sayılan görüntü başka bir çiftte kopya olmamalı.
    # Olursa asıl görüntü de aramadan çıkar; liste yazılmadan durulur.
    zincir = kopyalar[kopyalar["asil_id"].isin(kopyalar["goruntu_id"])]
    if len(zincir):
        raise ValueError(
            f"Kopya zinciri: asıl sayılan {len(zincir)} görüntü başka bir çiftte kopya olarak geçiyor. "
            f"{CIKTI.name} yazılmadı; çiftlerin asıl/kopya sırasını düzeltin:\n"
            + zincir.to_string(index=False))

    kopyalar.sort_values("goruntu_id").to_csv(CIKTI, index=False)

    print(f"ISIC listesi: {len(isic)} çift, ek liste: {len(ek)} çift")
    print(f"Kopya olarak işaretlenecek görüntü: {len(kopyalar)}")
    print(kopyalar["kaynak"].value_counts().to_string())

    # Ek çiftlerin hasta/lezyon/teşhis bilgisi (DBR-92 ve rapor için)
    etiket = pd.read_csv(ISIC_ETIKET, index_col="image_name")
    print("\nEk çiftlerin ISIC 2020 bilgileri:")
    for _, s in ek.iterrows():
        a, b = s["image_name_1"], s["image_name_2"]
        if a in etiket.index and b in etiket.index:
            ea, eb = etiket.loc[a], etiket.loc[b]
            print(f"{a} / {b} | hasta: {ea.patient_id} / {eb.patient_id} | "
                  f"lezyon: {ea.lesion_id} / {eb.lesion_id} | "
                  f"teşhis: {ea.diagnosis} / {eb.diagnosis}")
        else:
            print(f"{a} / {b} | HAM10000 görüntüsü, ISIC 2020 etiketlerinde yok")

    print(f"\nYazıldı: {CIKTI}")


if __name__ == "__main__":
    main()