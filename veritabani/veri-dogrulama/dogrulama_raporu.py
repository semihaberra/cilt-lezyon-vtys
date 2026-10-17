import pandas as pd
from pathlib import Path

dosya_yolu = input("CSV veya ZIP dosyasinin yolunu gir: ")
dosya_yolu = dosya_yolu.strip().strip('"')

if not Path(dosya_yolu).is_file():
    print("HATA Dosya bulunamadi!")
    raise SystemExit

veri = pd.read_csv(dosya_yolu)

rapor = []

def sorun_ekle(kosul, alan, aciklama, tur):
    for i in veri.index[kosul]:
        rapor.append({
            "csv_satiri": i + 2,
            "image_name": veri.at[i, "image_name"],
            "alan": alan,
            "sorun": aciklama,
            "tur": tur
        })


sorun_ekle(
    veri["image_name"].isna(),
    "image_name",
    "Goruntu kimligi eksik",
    "HATA"
)


sorun_ekle(
    veri["image_name"].notna()
    & veri["image_name"].duplicated(keep=False),
    "image_name",
    "Tekrarlanan goruntu kimligi",
    "HATA"
)


sorun_ekle(
    veri["patient_id"].isna(),
    "patient_id",
    "Hasta kimligi eksik",
    "HATA"
)


sorun_ekle(
    veri["age_approx"].isna(),
    "age_approx",
    "Yas bilgisi eksik",
    "UYARI"
)


yas = pd.to_numeric(veri["age_approx"], errors="coerce")

sorun_ekle(
    veri["age_approx"].notna()
    & (yas.isna() | (yas < 0) | (yas > 120)),
    "age_approx",
    "Gecersiz yas degeri",
    "HATA"
)


sorun_ekle(
    veri["sex"].isna(),
    "sex",
    "Cinsiyet bilgisi eksik",
    "UYARI"
)


gecerli_cinsiyetler = ["male", "female", "unknown"]

sorun_ekle(
    veri["sex"].notna()
    & ~veri["sex"].isin(gecerli_cinsiyetler),
    "sex",
    "Taninmayan cinsiyet degeri",
    "HATA"
)


sorun_ekle(
    veri["anatom_site_general_challenge"].isna(),
    "anatom_site_general_challenge",
    "Anatomik bolge eksik",
    "UYARI"
)


sorun_ekle(
    veri["diagnosis"].isna(),
    "diagnosis",
    "Teshis bilgisi eksik",
    "HATA"
)


if "lesion_id" not in veri.columns:
    rapor.append({
        "csv_satiri": "",
        "image_name": "",
        "alan": "lesion_id",
        "sorun": "Lezyon kimligi yok; celiski kontrolu yapilamadi",
        "tur": "BILGI"
    })
else:
    for alan in ["patient_id", "diagnosis"]:
        farkli_deger = (
            veri.groupby("lesion_id")[alan]
            .transform("nunique") > 1
        )

        sorun_ekle(
            farkli_deger,
            alan,
            "Ayni lezyonda celiskili " + alan,
            "HATA"
        )


rapor_df = pd.DataFrame(
    rapor,
    columns=["csv_satiri", "image_name", "alan", "sorun", "tur"]
)

cikti_yolu = Path(dosya_yolu).parent / "dogrulama_raporu.csv"

rapor_df.to_csv(cikti_yolu, index=False, encoding="utf-8-sig", sep=";")

print("\n--- DOGRULAMA SONUCLARI ---")
print("Toplam kontrol edilen kayit:", len(veri))
print("Toplam rapor kaydi:", len(rapor_df))
print("\nSorun turlerine gore dagilim:")
print(rapor_df["tur"].value_counts())

print("\nRapor kaydedildi:")
print(cikti_yolu)
