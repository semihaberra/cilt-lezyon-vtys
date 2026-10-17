
import pandas as pd
from pathlib import Path

dosya_yolu = Path("veri/ust_veri.parquet")
rapor_yolu = Path("veri/dogrulama_raporu.csv")

if not dosya_yolu.is_file():
    print("HATA: ust_veri.parquet bulunamadi!")
    raise SystemExit

try:
    veri = pd.read_parquet(dosya_yolu)
except Exception as hata:
    print("Dosya okunamadi:", hata)
    raise SystemExit

veri = veri.reset_index(drop=True)

gerekli_sutunlar = [
    "goruntu_id",
    "veri_seti",
    "hasta_id",
    "lezyon_id",
    "yas",
    "cinsiyet_kod",
    "bolge_kod",
    "teshis_kod",
    "dosya_yolu",
    "dosya_var"
]

eksik_sutunlar = [
    sutun for sutun in gerekli_sutunlar
    if sutun not in veri.columns
]

if eksik_sutunlar:
    print("HATA: Eksik sutunlar:", eksik_sutunlar)
    raise SystemExit


def metin_hazirla(sutun):
    sonuc = veri[sutun].astype("string").str.strip()
    sonuc = sonuc.mask(sonuc.eq("").fillna(False))
    return sonuc


goruntu = metin_hazirla("goruntu_id")
kaynak = metin_hazirla("veri_seti").str.lower()
hasta = metin_hazirla("hasta_id")
lezyon = metin_hazirla("lezyon_id")
cinsiyet = metin_hazirla("cinsiyet_kod").str.lower()
bolge = metin_hazirla("bolge_kod")
teshis = metin_hazirla("teshis_kod")
gorsel_yolu = metin_hazirla("dosya_yolu")

rapor = []


def sorun_ekle(kosul, alan, aciklama, tur):
    kosul = pd.Series(
        kosul, index=veri.index
    ).fillna(False).astype(bool)

    for i in veri.index[kosul]:
        rapor.append({
            "kayit_no": int(i) + 1,
            "veri_seti": kaynak.loc[i],
            "goruntu_id": goruntu.loc[i],
            "lezyon_id": lezyon.loc[i],
            "alan": alan,
            "sorun": aciklama,
            "tur": tur
        })


sorun_ekle(
    goruntu.isna(),
    "goruntu_id",
    "Goruntu kimligi eksik",
    "HATA"
)

sorun_ekle(
    goruntu.notna() & goruntu.duplicated(keep=False),
    "goruntu_id",
    "Tekrarlanan goruntu kimligi",
    "HATA"
)

sorun_ekle(
    lezyon.isna(),
    "lezyon_id",
    "Lezyon kimligi eksik",
    "HATA"
)

gecerli_kaynaklar = ["isic2020", "ham10000"]

sorun_ekle(
    kaynak.isna() | ~kaynak.isin(gecerli_kaynaklar),
    "veri_seti",
    "Gecersiz veri seti",
    "HATA"
)

sorun_ekle(
    (kaynak == "isic2020") & hasta.isna(),
    "hasta_id",
    "ISIC hasta kimligi eksik",
    "HATA"
)

yas_metin = veri["yas"].astype("string").str.strip()

yas_eksik = (
    veri["yas"].isna()
    | yas_metin.eq("").fillna(False)
)

yas = pd.to_numeric(veri["yas"], errors="coerce")

yas_gecersiz = (
    ~yas_eksik
    & (yas.isna() | (yas < 0) | (yas > 120))
)

sorun_ekle(
    yas_eksik,
    "yas",
    "Yas bilgisi eksik",
    "UYARI"
)

sorun_ekle(
    yas_gecersiz,
    "yas",
    "Gecersiz yas degeri",
    "HATA"
)

gecerli_cinsiyetler = ["male", "female", "unknown"]

sorun_ekle(
    cinsiyet.isna(),
    "cinsiyet_kod",
    "Cinsiyet bilgisi eksik",
    "UYARI"
)

sorun_ekle(
    cinsiyet.notna()
    & ~cinsiyet.isin(gecerli_cinsiyetler),
    "cinsiyet_kod",
    "Gecersiz cinsiyet kodu",
    "HATA"
)

sorun_ekle(
    bolge.isna(),
    "bolge_kod",
    "Anatomik bolge eksik",
    "UYARI"
)

sorun_ekle(
    teshis.isna(),
    "teshis_kod",
    "Teshis kodu eksik",
    "HATA"
)

sorun_ekle(
    gorsel_yolu.isna(),
    "dosya_yolu",
    "Goruntu dosya yolu eksik",
    "HATA"
)

sorun_ekle(
    ~veri["dosya_var"].eq(True).fillna(False),
    "dosya_var",
    "Goruntu dosyasi mevcut olarak isaretlenmemis",
    "HATA"
)

kontrol = pd.DataFrame({
    "veri_seti": kaynak,
    "lezyon_id": lezyon,
    "hasta_id": hasta,
    "teshis_kod": teshis,
    "bolge_kod": bolge
})

gruplar = kontrol.groupby(
    ["veri_seti", "lezyon_id"],
    dropna=True
)

for alan, aciklama, tur in [
    (
        "hasta_id",
        "Ayni lezyonda farkli hasta kimligi",
        "HATA"
    ),
    (
        "teshis_kod",
        "Ayni lezyonda farkli teshis",
        "HATA"
    ),
    (
        "bolge_kod",
        "Ayni lezyonda farkli anatomik bolge",
        "UYARI"
    )
]:
    celiski = (
        gruplar[alan]
        .transform("nunique")
        .gt(1)
        .fillna(False)
    )

    sorun_ekle(
        celiski,
        alan,
        aciklama,
        tur
    )

ortak_kimlik = (
    kontrol.groupby("lezyon_id", dropna=True)["veri_seti"]
    .transform("nunique")
    .gt(1)
    .fillna(False)
)

sorun_ekle(
    ortak_kimlik,
    "lezyon_id",
    "Iki veri setinde ayni lezyon kimligi",
    "HATA"
)

sutunlar = [
    "kayit_no",
    "veri_seti",
    "goruntu_id",
    "lezyon_id",
    "alan",
    "sorun",
    "tur"
]

rapor_df = pd.DataFrame(
    rapor,
    columns=sutunlar
)

rapor_df.to_csv(
    rapor_yolu,
    index=False,
    encoding="utf-8-sig",
    sep=";"
)

print("\n--- ORTAK METADATA DOGRULAMA ---")

print("Toplam goruntu:", len(veri))

print("\n--- VERI SETI DAGILIMI ---")
print(kaynak.value_counts(dropna=False))

print("\n--- HATA VE UYARI SAYILARI ---")
print("HATA:", (rapor_df["tur"] == "HATA").sum())
print("UYARI:", (rapor_df["tur"] == "UYARI").sum())

print("\n--- ALAN BAZINDA SORUNLAR ---")
print(rapor_df["alan"].value_counts())

print("\n--- SORUN BULUNAN FARKLI GORUNTU ---")
print(rapor_df["goruntu_id"].nunique())

print("\n--- RAPOR KAYDEDILDI ---")
print(rapor_yolu.resolve())

print("\n--- KONTROL TAMAMLANDI ---")
