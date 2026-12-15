"""ISIC 2020 ve HAM10000 üst verilerini görüntü dosyalarıyla eşleştirir, ortak sütunlara getirir,
ISIC'in kopya listesindeki görüntüleri işaretler ve veri/ust_veri.parquet dosyasını üretir.

Çalıştırma (proje klasöründen):  python -m goruntu_isleme.veri_hazirla
"""
from pathlib import Path

import pandas as pd

from goruntu_isleme.sozlukler import (
    teshis_tr, bolge_tr, cinsiyet_tr, ham_teshis_kod, ham_bolge_kod, KOTU_HUYLU_HAM,
)

VERI = Path("veri")


def isic2020_hazirla() -> pd.DataFrame:
    kaynak = pd.read_csv(VERI / "ISIC_2020_Training_GroundTruth_v2.csv")
    return pd.DataFrame({
        "goruntu_id": kaynak["image_name"],
        "veri_seti": "isic2020",
        "dosya_yolu": "isic512/train/" + kaynak["image_name"] + ".jpg",
        "hasta_id": kaynak["patient_id"],
        "lezyon_id": kaynak["lesion_id"],
        "yas": kaynak["age_approx"],
        "cinsiyet_kod": kaynak["sex"],
        "bolge_kod": kaynak["anatom_site_general_challenge"],
        "bolge_orijinal": kaynak["anatom_site_general_challenge"],
        "teshis_kod": kaynak["diagnosis"],
        "teshis_orijinal": kaynak["diagnosis"],
        "kotu_huylu": kaynak["target"] == 1,
    })


def ham10000_hazirla() -> pd.DataFrame:
    kaynak = pd.read_csv(VERI / "ham10000" / "HAM10000_metadata.csv")

    # Görüntüler iki klasöre bölünmüş; her görüntünün hangi klasörde olduğunu bul
    yollar = {}
    for parca in ["HAM10000_images_part_1", "HAM10000_images_part_2"]:
        for p in (VERI / "ham10000" / parca).glob("*.jpg"):
            yollar[p.stem] = f"ham10000/{parca}/{p.name}"

    # "unknown" yazılan değerleri boş (NULL) yap
    cinsiyet = kaynak["sex"].where(kaynak["sex"] != "unknown")
    bolge = kaynak["localization"].where(kaynak["localization"] != "unknown")

    return pd.DataFrame({
        "goruntu_id": kaynak["image_id"],
        "veri_seti": "ham10000",
        "dosya_yolu": kaynak["image_id"].map(yollar),
        "hasta_id": None,  # HAM10000'de hasta kimliği yok
        "lezyon_id": kaynak["lesion_id"],
        "yas": kaynak["age"],
        "cinsiyet_kod": cinsiyet,
        "bolge_kod": bolge.map(ham_bolge_kod),
        "bolge_orijinal": bolge,
        "teshis_kod": kaynak["dx"].map(ham_teshis_kod),
        "teshis_orijinal": kaynak["dx"],
        "kotu_huylu": kaynak["dx"].isin(KOTU_HUYLU_HAM),
    })


def kopya_isaretle(ust: pd.DataFrame) -> pd.DataFrame:
    """ISIC'in kopya listesindeki her çiftin ikinci görüntüsünü kopya olarak işaretler.

    Çiftin ilk görüntüsü asıl kabul edilir. Kopyalar silinmez ve kaynak değerleri değiştirilmez;
    yalnızca benzer vaka aramasında ve değerlendirmede kullanılmamaları için işaretlenir.
    """
    kopya = pd.read_csv(VERI / "ISIC_2020_Training_Duplicates.csv")
    kopya = kopya.apply(lambda s: s.str.replace(".jpg", "", regex=False))
    asil = dict(zip(kopya["image_name_2"], kopya["image_name_1"]))
    ust["kopya_asil_id"] = ust["goruntu_id"].map(asil)  # kopyaysa asıl görüntünün kimliği, değilse boş
    ust["kopya_mi"] = ust["kopya_asil_id"].notna()
    return ust


def kontrol_et(ust: pd.DataFrame) -> None:
    print("Veri setine göre satır sayısı:")
    print(ust["veri_seti"].value_counts().to_string())                          # 33126 ve 10015 olmalı
    print("Dosyası olmayan satır      :", (~ust["dosya_var"]).sum())            # 0 olmalı
    print("İki sette ortak görüntü    :", ust["goruntu_id"].duplicated().sum()) # 0 olmalı
    print("Eşlenmeyen HAM bölgesi     :",
          list(ust.loc[ust["bolge_orijinal"].notna() & ust["bolge_kod"].isna(), "bolge_orijinal"].unique()))
    for kod, tr in [("teshis_kod", "teshis"), ("bolge_kod", "bolge"), ("cinsiyet_kod", "cinsiyet")]:
        print(f"Çevrilemeyen {kod:13}:", list(ust.loc[ust[kod].notna() & ust[tr].isna(), kod].unique()))
    print()
    print("Kopya olarak işaretlenen   :", ust["kopya_mi"].sum())                # 425'e yakın olmalı
    asil_da_kopya = ust.loc[ust["kopya_mi"], "kopya_asil_id"].isin(ust.loc[ust["kopya_mi"], "goruntu_id"]).sum()
    print("Asılı da kopya olan        :", asil_da_kopya)                         # 0 olmalı
    print("Aramada kullanılacak       :", (~ust["kopya_mi"]).sum())
    print()
    print("Kötü huylu görüntü sayısı:")
    print(ust.groupby("veri_seti")["kotu_huylu"].sum().to_string())
    print("Lezyon sayısı:")
    print(ust.groupby("veri_seti")["lezyon_id"].nunique().to_string())


def main() -> None:
    ust = pd.concat([isic2020_hazirla(), ham10000_hazirla()], ignore_index=True)

    # Türkçe gösterim adları; boş değerler boş kalır
    ust["teshis"] = ust["teshis_kod"].map(teshis_tr)
    ust["bolge"] = ust["bolge_kod"].map(bolge_tr)
    ust["cinsiyet"] = ust["cinsiyet_kod"].map(cinsiyet_tr)

    # Her satırın görüntü dosyası gerçekten var mı?
    ust["dosya_var"] = ust["dosya_yolu"].map(lambda y: isinstance(y, str) and (VERI / y).exists())

    ust = kopya_isaretle(ust)
    kontrol_et(ust)

    ust.to_parquet(VERI / "ust_veri.parquet", index=False)
    print("Kaydedildi:", VERI / "ust_veri.parquet", "→", len(ust), "satır")


if __name__ == "__main__":
    main()