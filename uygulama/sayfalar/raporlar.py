"""Rapor ekranı (FR-09, FR-36, FR-41 – FR-45, FR-48).

Raporlar PostgreSQL'den hesaplanır (vt.rapor): FR-41 – FR-44 için 005_gorunumler.sql'deki
görünümlerle aynı mantıkta parametreli sorgular (veri seti ve "yalnızca teşhisi bilinenler"
filtreleri için), FR-45 için doğrudan v_gunluk_sorgu_istatistikleri görünümü (yalnızca yönetici).
"""
import io

import plotly.express as px
import streamlit as st

from kimlik import rol_gerekli
from vt import VtHatasi, rapor

kullanici = rol_gerekli("hekim", "yonetici")

VERI_SETLERI = {"isic2020": "ISIC 2020", "ham10000": "HAM10000"}
# ekrandaki ad -> vt.rapor anahtari (dosya adi olarak da kullanilir); FR-45 yalnizca yoneticiye
RAPORLAR = {
    "Anatomik bölgeye göre teşhis dağılımı (FR-41)": "bolge_teshis",
    "Yaş gruplarına göre kötü huylu oranı (FR-42)": "yas_kotu_huylu",
    "Cinsiyete göre teşhis dağılımı (FR-43)": "cinsiyet_teshis",
    "Hasta başına görüntü sayısı (FR-44)": "hasta_basina_goruntu",
}
if kullanici["rol"] == "yonetici":
    RAPORLAR["Günlük sorgu sayısı ve yanıt süreleri (FR-45)"] = "gunluk_sorgu"


def teshis_renkleri(teshisler):
    """Her teşhise sabit bir renk: filtre değişince renkler kaymaz.
    Arama ekranıyla uyumlu: melanom kırmızı, bilinmiyor gri."""
    paleti = px.colors.qualitative.Safe + px.colors.qualitative.Pastel
    digerleri = sorted(t for t in set(teshisler) if t not in ("melanom", "bilinmiyor"))
    renkler = dict(zip(digerleri, paleti))
    renkler.update({"melanom": "#d62728", "bilinmiyor": "lightgray"})
    return renkler


def grafik(ad, tablo):                                 # FR-48: grafik
    if ad in ("bolge_teshis", "cinsiyet_teshis"):
        x = "bölge" if ad == "bolge_teshis" else "cinsiyet"
        return px.bar(tablo, x=x, y="lezyon", color="teşhis", barmode="stack",
                      color_discrete_map=teshis_renkleri(tablo["teşhis"]))
    if ad == "yas_kotu_huylu":
        return px.bar(tablo, x="yaş grubu", y="kötü huylu oranı (%)", text="kötü huylu oranı (%)")
    if ad == "hasta_basina_goruntu":
        return px.bar(tablo, x="hasta başına görüntü", y="hasta sayısı")
    # FR-45: gunler kategori olarak (saat ekseni olmadan) gosterilir
    gunluk = tablo.assign(gün=[f"{g:%d.%m.%Y}" for g in tablo["gün"]])
    sekil = px.line(gunluk, x="gün", y=["ortalama (ms)", "p95 (ms)"], markers=True,
                    labels={"value": "yanıt süresi (ms)", "variable": ""},
                    color_discrete_sequence=["#5DCAA5", "#EF9F27"])
    sekil.update_xaxes(type="category")
    return sekil


def sorgu_sayisi_grafigi(tablo):                      # FR-45: gunluk sorgu sayisi
    gunluk = tablo.assign(gün=[f"{g:%d.%m.%Y}" for g in tablo["gün"]])
    sekil = px.bar(gunluk, x="gün", y="sorgu sayısı", text="sorgu sayısı", height=260)
    sekil.update_xaxes(type="category")
    return sekil


def disa_aktar(tablo, ad):                            # FR-36
    st.markdown("**Dışa aktar**")
    c1, c2, c3 = st.columns(3)
    c1.download_button("CSV", tablo.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                       f"{ad}.csv", "text/csv")
    c2.download_button("JSON", tablo.to_json(orient="records", force_ascii=False, indent=2,
                                             date_format="iso").encode("utf-8"),
                       f"{ad}.json", "application/json")
    try:
        tampon = io.BytesIO()
        tablo.to_excel(tampon, index=False, sheet_name="rapor")
        c3.download_button("Excel (XLSX)", tampon.getvalue(), f"{ad}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except ImportError:
        c3.caption("Excel için openpyxl kurulu değil: pip install openpyxl")


st.title("Raporlar")

c1, c2, c3 = st.columns([2, 1, 1])
secim = c1.selectbox("Rapor türü", list(RAPORLAR))
ad = RAPORLAR[secim]
filtreli = ad != "gunluk_sorgu"                      # FR-45 veri setine göre değil, sorgulara göre
setler = c2.multiselect("Veri seti", list(VERI_SETLERI), default=list(VERI_SETLERI),
                        format_func=VERI_SETLERI.get, placeholder="Seçiniz", disabled=not filtreli)
c3.write("")
yalniz_bilinen = c3.checkbox("Yalnızca teşhisi bilinenler", disabled=not filtreli)

if filtreli and not setler:
    st.warning("En az bir veri seti seçin.")
    st.stop()

try:
    tablo = rapor(kullanici["id"], kullanici["rol"], ad, tuple(sorted(setler)), yalniz_bilinen)
    sayilar = (rapor(kullanici["id"], kullanici["rol"], "sayilar", tuple(sorted(setler)),
                     yalniz_bilinen).iloc[0] if filtreli else None)
except VtHatasi as e:
    st.error(str(e))
    st.stop()

if tablo.empty:
    st.info("Henüz sorgu kaydı yok." if ad == "gunluk_sorgu"
            else "Seçimlere uyan kayıt yok. Veri seti seçimini kontrol edin.")
    st.stop()

if filtreli:
    adet = f"{int(sayilar['goruntu']):,}".replace(",", ".")
    st.caption(f"{adet} görüntü üzerinden, kopyalar hariç · kaynak: PostgreSQL")
else:
    st.caption("Kaydedilen bütün aramalar, gün gün · kaynak: v_gunluk_sorgu_istatistikleri")

sol, sag = st.columns([3, 2])
with sol:
    st.plotly_chart(grafik(ad, tablo), width="stretch")
    if ad == "gunluk_sorgu":
        st.plotly_chart(sorgu_sayisi_grafigi(tablo), width="stretch")
with sag:
    st.dataframe(tablo, hide_index=True, width="stretch")   # FR-48: tablo
    disa_aktar(tablo, ad)

if ad in ("bolge_teshis", "cinsiyet_teshis"):
    st.caption("Sayılar lezyon başınadır: aynı lezyonun birden çok görüntüsü bir kez sayılır.")
if ad == "yas_kotu_huylu" and int(sayilar["yas_sifir"]):
    st.caption(f"Yaşı 0 olarak kayıtlı {int(sayilar['yas_sifir'])} görüntü 0-19 grubunda "
               "sayıldı (DBR-141).")
if ad == "hasta_basina_goruntu" and "ham10000" in setler:
    st.caption("HAM10000'de hasta kimliği olmadığı için bu raporda yalnızca ISIC 2020 görüntüleri yer alır.")
if ad == "gunluk_sorgu":
    st.caption("p95: sorguların %95'i bu sürenin altında yanıtlandı. Günler veritabanı saat "
               "dilimine (UTC) göre gruplanır.")

st.caption("Raporlar toplu istatistiktir; ekranda kişisel veri yer almaz.")
