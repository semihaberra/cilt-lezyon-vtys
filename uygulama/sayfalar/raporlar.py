"""Rapor ekranı (FR-09, FR-36, FR-41 – FR-44, FR-48).

Hesaplar şimdilik veri/ust_veri.parquet üzerinden pandas ile yapılıyor.
Nehir'in rapor sorguları (SQL, FR-41 – FR-45) hazır olunca yalnızca
veri_getir() ve rapor fonksiyonları onlarla değiştirilecek; ekran aynı kalacak.
"""
import io
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from kimlik import rol_gerekli

rol_gerekli("hekim", "yonetici")

VERI = Path(__file__).resolve().parents[2] / "veri"
VERI_SETLERI = {"isic2020": "ISIC 2020", "ham10000": "HAM10000"}
YAS_SINIRLARI = [0, 20, 40, 60, 80, 200]
YAS_ETIKETLERI = ["0–19", "20–39", "40–59", "60–79", "80+"]


@st.cache_data
def veri_getir():
    df = pd.read_parquet(VERI / "ust_veri.parquet")
    df = df[~df["kopya_mi"].fillna(False).astype(bool)]   # kopyalar raporlara girmez (DBR-45)
    df = df.copy()
    df["kotu_huylu"] = df["kotu_huylu"].fillna(False).astype(bool)
    df["teshis"] = df["teshis"].fillna("bilinmiyor")
    return df


@st.cache_data
def teshis_renkleri():
    """Her teşhise sabit bir renk: filtre değişince renkler kaymaz.
    Arama ekranıyla uyumlu: melanom kırmızı, bilinmiyor gri."""
    paleti = px.colors.qualitative.Safe + px.colors.qualitative.Pastel
    teshisler = sorted(t for t in veri_getir()["teshis"].unique() if t not in ("melanom", "bilinmiyor"))
    renkler = dict(zip(teshisler, paleti))
    renkler.update({"melanom": "#d62728", "bilinmiyor": "lightgray"})
    return renkler


def capraz(df, sutun, baslik):
    """sutun × teşhis dağılımı: FR-41 (bölge) ve FR-43 (cinsiyet)."""
    d = df.assign(**{sutun: df[sutun].fillna("bilinmiyor")})
    t = d.groupby([sutun, "teshis"]).size().reset_index(name="görüntü")
    t["oran (%)"] = (100 * t["görüntü"] / t.groupby(sutun)["görüntü"].transform("sum")).round(1)
    t = t.rename(columns={sutun: baslik, "teshis": "teşhis"})
    fig = px.bar(t, x=baslik, y="görüntü", color="teşhis", barmode="stack",
                 color_discrete_map=teshis_renkleri())
    return t, fig


def bolge_teshis(df):                                 # FR-41
    return capraz(df, "bolge", "bölge")


def cinsiyet_teshis(df):                              # FR-43
    return capraz(df, "cinsiyet", "cinsiyet")


def yas_kotu_huylu(df):                               # FR-42
    d = df.dropna(subset=["yas"]).copy()
    d["yaş grubu"] = pd.cut(d["yas"], YAS_SINIRLARI, labels=YAS_ETIKETLERI, right=False)
    t = (d.groupby("yaş grubu", observed=True)
           .agg(görüntü=("goruntu_id", "size"), kotu=("kotu_huylu", "sum"))
           .reset_index())
    t["kötü huylu oranı (%)"] = (100 * t["kotu"] / t["görüntü"]).round(1)
    t = t.rename(columns={"kotu": "kötü huylu"})
    t["yaş grubu"] = t["yaş grubu"].astype(str)
    fig = px.bar(t, x="yaş grubu", y="kötü huylu oranı (%)", text="kötü huylu oranı (%)")
    return t, fig


def hasta_basina_goruntu(df):                         # FR-44
    sayi = df.dropna(subset=["hasta_id"]).groupby("hasta_id").size()
    t = sayi.value_counts().sort_index().reset_index()
    t.columns = ["hasta başına görüntü", "hasta sayısı"]
    fig = px.bar(t, x="hasta başına görüntü", y="hasta sayısı")
    return t, fig


RAPORLAR = {
    "Anatomik bölgeye göre teşhis dağılımı (FR-41)": (bolge_teshis, "bolge_teshis"),
    "Yaş gruplarına göre kötü huylu oranı (FR-42)": (yas_kotu_huylu, "yas_kotu_huylu"),
    "Cinsiyete göre teşhis dağılımı (FR-43)": (cinsiyet_teshis, "cinsiyet_teshis"),
    "Hasta başına görüntü sayısı (FR-44)": (hasta_basina_goruntu, "hasta_basina_goruntu"),
}


def disa_aktar(tablo, ad):                            # FR-36
    st.markdown("**Dışa aktar**")
    c1, c2, c3 = st.columns(3)
    c1.download_button("CSV", tablo.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                       f"{ad}.csv", "text/csv")
    c2.download_button("JSON", tablo.to_json(orient="records", force_ascii=False, indent=2).encode("utf-8"),
                       f"{ad}.json", "application/json")
    try:
        tampon = io.BytesIO()
        tablo.to_excel(tampon, index=False, sheet_name="rapor")
        c3.download_button("Excel (XLSX)", tampon.getvalue(), f"{ad}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except ImportError:
        c3.caption("Excel için openpyxl kurulu değil: pip install openpyxl")


st.title("Raporlar")

try:
    df = veri_getir()
except FileNotFoundError:
    st.error("Üst veri dosyası bulunamadı (veri/ust_veri.parquet). Veriyi indirip veri klasörüne koyun.")
    st.stop()
except KeyError as e:
    st.error(f"Üst veride gerekli sütun eksik: {e}. Güncel ust_veri.parquet'i indirin.")
    st.stop()

c1, c2, c3 = st.columns([2, 1, 1])
secim = c1.selectbox("Rapor türü", list(RAPORLAR))
setler = c2.multiselect("Veri seti", list(VERI_SETLERI), default=list(VERI_SETLERI),
                        format_func=VERI_SETLERI.get, placeholder="Seçiniz")
c3.write("")
yalniz_bilinen = c3.checkbox("Yalnızca teşhisi bilinenler")

fonksiyon, dosya_adi = RAPORLAR[secim]
d = df[df["veri_seti"].isin(setler)]
if yalniz_bilinen:
    d = d[d["teshis_kod"] != "unknown"]
if fonksiyon is hasta_basina_goruntu:
    d = d.dropna(subset=["hasta_id"])                  # HAM10000'de hasta kimliği yok
if d.empty:
    st.warning("Seçimlere uyan kayıt yok. Veri seti seçimini kontrol edin.")
    st.stop()
tablo, grafik = fonksiyon(d)
adet = f"{len(d):,}".replace(",", ".")
st.caption(f"{adet} görüntü üzerinden, kopyalar hariç")

sol, sag = st.columns([3, 2])
with sol:
    st.plotly_chart(grafik, width="stretch")       # FR-48: grafik
with sag:
    st.dataframe(tablo, hide_index=True, width="stretch")   # FR-48: tablo
    disa_aktar(tablo, dosya_adi)

if fonksiyon is yas_kotu_huylu:
    sifir = int((d["yas"] == 0).sum())
    if sifir:
        st.caption(f"Yaşı 0 olarak kayıtlı {sifir} görüntü 0–19 grubunda sayıldı (DBR-141).")
if fonksiyon is hasta_basina_goruntu and "ham10000" in setler:
    st.caption("HAM10000'de hasta kimliği olmadığı için bu raporda yalnızca ISIC 2020 görüntüleri yer alır.")

st.caption("Raporlar toplu istatistiktir; ekranda kişisel veri yer almaz.")