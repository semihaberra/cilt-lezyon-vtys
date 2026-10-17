"""Gecici vaka deposu: gercek ust veriyi okur, yalnizca benzerlik skorunu rastgele uretir.
Gercek VakaDeposu (pgvector / Qdrant) hazir olunca kaldirilacak."""
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
import pandas as pd

VERI = Path(__file__).resolve().parent.parent / "veri"

@dataclass
class Filtre:
    yas_min: int | None = None          # None ise yasa gore filtrelenmez
    yas_max: int | None = None
    cinsiyet: str | None = None
    bolge: str | None = None
    teshisler: list[str] = field(default_factory=list)
    yalniz_bilinen: bool = False
    min_benzerlik: float = 0.0

@dataclass
class Sonuc:
    goruntu_id: str
    lezyon_id: str
    benzerlik: float
    teshis: str
    kotu_huylu: bool
    yas: float | None
    cinsiyet: str
    bolge: str
    dosya_yolu: str

class SahteDepo:
    def __init__(self):
        df = pd.read_parquet(VERI / "ust_veri.parquet")
        # Yalnizca bu bilgisayarda goruntusu olan vakalar (HAM10000 henuz indirilmedi)
        df = df[df["dosya_yolu"].map(lambda y: (VERI / y).exists())]
        self.df = df.reset_index(drop=True)
        self._rng = np.random.default_rng()

    def secenekler(self, sutun):
        return sorted(self.df[sutun].dropna().unique())

    def ara(self, vektor, model, k, filtre):
        d = self.df
        if filtre.yas_min is not None:
            d = d[d["yas"].between(filtre.yas_min, filtre.yas_max)]
        if filtre.cinsiyet:
            d = d[d["cinsiyet"] == filtre.cinsiyet]
        if filtre.bolge:
            d = d[d["bolge"] == filtre.bolge]
        if filtre.teshisler:
            d = d[d["teshis"].isin(filtre.teshisler)]
        if filtre.yalniz_bilinen:
            d = d[d["teshis"] != "bilinmiyor"]
        if d.empty:
            return []
        secilen = d.sample(min(k, len(d)), random_state=self._rng)
        skorlar = np.sort(self._rng.uniform(0.70, 0.97, len(secilen)))[::-1]
        sonuclar = [
            Sonuc(r.goruntu_id, r.lezyon_id, round(float(s), 3), r.teshis, bool(r.kotu_huylu),
                  None if pd.isna(r.yas) else float(r.yas), r.cinsiyet, r.bolge, r.dosya_yolu)
            for r, s in zip(secilen.itertuples(), skorlar)
        ]
        return [s for s in sonuclar if s.benzerlik >= filtre.min_benzerlik]