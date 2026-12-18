"""ISIC 2020 ve HAM10000 üst verilerini görüntü dosyalarıyla eşleştirir, ortak sütunlara getirir,
kopya listesindeki (goruntu_isleme/kopyalar.csv) görüntüleri işaretler ve veri/ust_veri.parquet
dosyasını üretir.

Kopya listesi kopya_listesi.py ile üretilir: ISIC'in resmi kopya listesi (425 çift) + vektör
taramasıyla bulunup piksel düzeyinde doğrulanan ek çiftler (11 çift) = 436 kopya.

Denetimlerden biri başarısız olursa (görüntü dosyası bulunamayan satır, iki kez geçen görüntü
kimliği, kopya listesiyle tutmayan kopya sayısı, kopya zinciri) hata verilir ve parquet yazılmaz.

Çalıştırma (proje klasöründen):  python -m goruntu_isleme.veri_hazirla
"""
from pathlib import Path

import pandas as pd

from goruntu_isleme.sozlukler import (
    teshis_tr, bolge_tr, cinsiyet_tr, ham_teshis_kod, ham_bolge_kod, KOTU_HUYLU_HAM,
)

VERI = Path("veri")
KOPYA_LISTESI = Path(__file__).resolve().parent / "kopyalar.csv"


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


def kopya_listesini_oku() -> pd.DataFrame:
    """goruntu_isleme/kopyalar.csv dosyasını okur (sütunlar: goruntu_id, asil_id, kaynak)."""
    kopya = pd.read_csv(KOPYA_LISTESI, dtype=str)
    eksik = {"goruntu_id", "asil_id", "kaynak"} - set(kopya.columns)
    if eksik:
        raise ValueError(f"{KOPYA_LISTESI.name} dosyasında eksik sütun: {sorted(eksik)}")
    return kopya


def kopya_isaretle(ust: pd.DataFrame) -> pd.DataFrame:
    """Kopya listesindeki her görüntüyü kopya olarak işaretler ve asıl görüntüsünü yazar.

    Her çiftte ilk görüntü asıl, ikincisi kopya kabul edilir (kural kopya_listesi.py'de uygulanır).
    Kopyalar silinmez ve kaynak değerleri değiştirilmez; yalnızca benzer vaka aramasında ve
    değerlendirmede kullanılmamaları için işaretlenir.
    """
    kopya = kopya_listesini_oku()

    # Listedeki her kimlik veri setinde bulunmalı; yoksa sessizce atlanmasın, hata versin
    bilinen = set(ust["goruntu_id"])
    bilinmeyen = sorted((set(kopya["goruntu_id"]) | set(kopya["asil_id"])) - bilinen)
    if bilinmeyen:
        raise ValueError(f"Kopya listesinde veri setinde olmayan {len(bilinmeyen)} kimlik var: {bilinmeyen[:10]}")

    asil = dict(zip(kopya["goruntu_id"], kopya["asil_id"]))
    ust["kopya_asil_id"] = ust["goruntu_id"].map(asil)  # kopyaysa asıl görüntünün kimliği, değilse boş
    ust["kopya_mi"] = ust["kopya_asil_id"].notna()
    return ust


def kontrol_et(ust: pd.DataFrame) -> None:
    """Sayıları yazdırır; veri tutarsızsa hata verir, böylece parquet yazılmaz."""
    dosyasiz = ust.loc[~ust["dosya_var"], "goruntu_id"]
    tekrar = ust.loc[ust["goruntu_id"].duplicated(keep=False), "goruntu_id"].unique()

    print("Veri setine göre satır sayısı:")
    print(ust["veri_seti"].value_counts().to_string())                          # 33126 ve 10015 olmalı
    print("Dosyası olmayan satır      :", len(dosyasiz))                        # 0 olmalı
    print("İki sette ortak görüntü    :", ust["goruntu_id"].duplicated().sum()) # 0 olmalı
    print("Eşlenmeyen HAM bölgesi     :",
          list(ust.loc[ust["bolge_orijinal"].notna() & ust["bolge_kod"].isna(), "bolge_orijinal"].unique()))
    for kod, tr in [("teshis_kod", "teshis"), ("bolge_kod", "bolge"), ("cinsiyet_kod", "cinsiyet")]:
        print(f"Çevrilemeyen {kod:13}:", list(ust.loc[ust[kod].notna() & ust[tr].isna(), kod].unique()))
    print()

    # Dosyası olmayan satırın vektörü üretilemez (NFR-05); iki kez geçen kimlik birincil anahtarı bozar
    if len(dosyasiz):
        raise ValueError(
            f"Görüntü dosyası bulunamayan {len(dosyasiz)} satır var (ilk 10: {dosyasiz.head(10).tolist()}). "
            "veri/ altındaki görüntü klasörlerini kontrol edin; parquet yazılmadı.")
    if len(tekrar):
        raise ValueError(
            f"Birden çok satırda geçen {len(tekrar)} görüntü kimliği var (ilk 10: {list(tekrar[:10])}); "
            "parquet yazılmadı.")

    beklenen_kopya = len(kopya_listesini_oku())                                  # 436
    kopya_sayisi = int(ust["kopya_mi"].sum())
    asil_da_kopya = int(ust.loc[ust["kopya_mi"], "kopya_asil_id"].isin(ust.loc[ust["kopya_mi"], "goruntu_id"]).sum())
    print("Kopya listesindeki satır   :", beklenen_kopya)
    print("Kopya olarak işaretlenen   :", kopya_sayisi)                         # listeyle aynı olmalı (436)
    print(ust.loc[ust["kopya_mi"], "veri_seti"].value_counts().to_string())
    print("Asılı da kopya olan        :", asil_da_kopya)                         # 0 olmalı
    print("Aramada kullanılacak       :", int((~ust["kopya_mi"]).sum()))        # 42705 olmalı

    # Sayılar tutmazsa parquet yazılmasın
    if kopya_sayisi != beklenen_kopya:
        raise ValueError(f"İşaretlenen kopya sayısı ({kopya_sayisi}) listeyle ({beklenen_kopya}) tutmuyor.")
    if asil_da_kopya != 0:
        raise ValueError(f"Asılı da kopya olan {asil_da_kopya} görüntü var (kopya zinciri).")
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