"""Veri setindeki goruntulerin ust verisi (FR-28): kimlikle secim ve kopya -> asil yonlendirmesi.
Entegrasyonda parquet yerine veritabanindaki guncel kayitlar kullanilacak."""
import pandas as pd
import streamlit as st

from sahte_depo import VERI


@st.cache_data
def ust_veri_kimlikleri():
    tablo = pd.read_parquet(VERI / "ust_veri.parquet").set_index("goruntu_id")
    if "kopya_asil_id" not in tablo.columns:      # eski parquet: kopya zinciri bilgisi yok
        tablo["kopya_asil_id"] = None
    return tablo[["lezyon_id", "hasta_id", "dosya_yolu", "dosya_var", "kopya_mi", "kopya_asil_id"]]


def veri_seti_kaydi(goruntu_id):
    tablo = ust_veri_kimlikleri()
    for aday in (goruntu_id, goruntu_id.upper()):
        if aday in tablo.index:
            return aday, tablo.loc[aday]
    return None, None


def asil_goruntu(kimlik, kayit):
    """Kopya isaretli goruntuyu asil goruntusune cevirir (zincir varsa sonuna kadar izler).
    Donus: (asil kimlik, asil kayit, gecilen kopya kimlikleri). Kopya degilse ayni kayit doner."""
    gecilen = []
    while bool(kayit["kopya_mi"]) and pd.notna(kayit["kopya_asil_id"]) and len(gecilen) < 10:
        asil_kimlik, asil = veri_seti_kaydi(str(kayit["kopya_asil_id"]))
        if asil is None or asil_kimlik in gecilen or asil_kimlik == kimlik:
            break
        gecilen.append(kimlik)
        kimlik, kayit = asil_kimlik, asil
    return kimlik, kayit, gecilen


def resim_yolu(goruntu_id):
    """Veri setindeki goruntunun dosya yolu; bulunamazsa None."""
    try:
        _, kayit = veri_seti_kaydi(goruntu_id)
    except FileNotFoundError:
        return None
    if kayit is None or not bool(kayit["dosya_var"]):
        return None
    yol = VERI / kayit["dosya_yolu"]
    return str(yol) if yol.is_file() else None
