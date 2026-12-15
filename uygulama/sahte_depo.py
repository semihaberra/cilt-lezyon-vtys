"""Gecici vaka deposu: gercek ust veriyi okur, yalnizca benzerlik skorunu rastgele uretir.
Gercek VakaDeposu (pgvector / Qdrant) hazir olunca kaldirilacak."""
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
import pandas as pd

VERI = Path(__file__).resolve().parent.parent / "veri"

@dataclass
class Filtre:
    # Filtre degerleri orijinal KODLARDIR (gercek depolarla ayni): "female", "torso", "melanoma"...
    yas_min: int | None = None
    yas_max: int | None = None
    cinsiyet: str | None = None
    bolge: str | None = None
    teshisler: list[str] = field(default_factory=list)
    yalniz_bilinen: bool = False
    haric_lezyon: str | None = None     # FR-06: veri setinden secilen goruntunun lezyonu
    haric_hasta: str | None = None      # FR-06: ayni hastanin diger goruntuleri
    min_benzerlik: float = 0.0

@dataclass
class Sonuc:
    # teshis, cinsiyet, bolge: ekranda gosterilecek Turkce adlar
    goruntu_id: str
    lezyon_id: str
    benzerlik: float
    teshis: str
    kotu_huylu: bool
    yas: float | None
    cinsiyet: str
    bolge: str
    dosya_yolu: str

def _metin(deger):
    # Bos (NaN/None) degerleri ekranda "bilinmiyor" goster
    return "bilinmiyor" if pd.isna(deger) else deger

class SahteDepo:
    def __init__(self):
        df = pd.read_parquet(VERI / "ust_veri.parquet")
        # Yalnizca bu bilgisayarda goruntusu olan vakalar
        df = df[df["dosya_yolu"].map(lambda y: isinstance(y, str) and (VERI / y).exists())]
        # DBR-45: ISIC kopya listesindeki goruntuler aramada kullanilmaz
        if "kopya_mi" in df.columns:
            df = df[~df["kopya_mi"].fillna(False).astype(bool)]
        self.df = df.reset_index(drop=True)
        self._rng = np.random.default_rng()

    def secenekler(self, kod_sutunu, ad_sutunu):
        """Filtre menusu icin {kod: Turkce ad} sozlugu, Turkce ada gore sirali."""
        d = self.df[[kod_sutunu, ad_sutunu]].dropna().drop_duplicates()
        return dict(sorted(zip(d[kod_sutunu], d[ad_sutunu]), key=lambda x: x[1]))

    def ara(self, vektor, model, k, filtre):
        d = self.df
        if filtre.yas_min is not None:
            d = d[d["yas"].between(filtre.yas_min, filtre.yas_max)]
        if filtre.cinsiyet:
            d = d[d["cinsiyet_kod"] == filtre.cinsiyet]
        if filtre.bolge:
            d = d[d["bolge_kod"] == filtre.bolge]
        if filtre.teshisler:
            d = d[d["teshis_kod"].isin(filtre.teshisler)]
        if filtre.yalniz_bilinen:
            d = d[d["teshis_kod"] != "unknown"]
        if filtre.haric_lezyon:
            d = d[d["lezyon_id"] != filtre.haric_lezyon]
        if filtre.haric_hasta:
            # Hasta kimligi bos olanlar (HAM10000) elenmez; SQL'deki IS DISTINCT FROM gibi
            d = d[d["hasta_id"].isna() | (d["hasta_id"] != filtre.haric_hasta)]
        if d.empty:
            return []
        secilen = d.sample(min(k, len(d)), random_state=self._rng)
        skorlar = np.sort(self._rng.uniform(0.70, 0.97, len(secilen)))[::-1]
        sonuclar = [
            Sonuc(r.goruntu_id, r.lezyon_id, round(float(s), 3), _metin(r.teshis), bool(r.kotu_huylu),
                  None if pd.isna(r.yas) else float(r.yas),
                  _metin(r.cinsiyet), _metin(r.bolge), r.dosya_yolu)
            for r, s in zip(secilen.itertuples(), skorlar)
        ]
        return [s for s in sonuclar if s.benzerlik >= filtre.min_benzerlik]