import time
import pandas as pd
import plotly.express as px
import streamlit as st
import json
from kimlik import rol_gerekli
from sahte_depo import SahteDepo, Filtre, VERI
from sahte_paylasim import sorgu_kaydet
from goruntu_isleme.kalite import denetle, GoruntuHatasi

rol_gerekli("hekim")

@st.cache_resource
def depo_getir():
    return SahteDepo()              # ileride: depo_olustur()

depo = depo_getir()

@st.cache_data
def anlamli_alt_sinir(model):
    """FR-26: Rastgele iki görüntünün ortalama benzerliği; bunun altı anlamlı değil.
    Değer Semiha'nın vektorler_<model>.json dosyasından okunur."""
    yol = VERI / "vektorler" / f"vektorler_{model}.json"
    try:
        bilgi = json.loads(yol.read_text(encoding="utf-8"))
        return round(bilgi["dogrulama"]["rastgele_ciftler_ortalama_benzerlik"], 2)
    except (FileNotFoundError, KeyError):
        return 0.0
st.title("Benzer vaka ara")

# --- Filtreler (FR-04, FR-24 - FR-27): ekranda Turkce ad, filtrede kod ---
cins = depo.secenekler("cinsiyet_kod", "cinsiyet")
bolg = depo.secenekler("bolge_kod", "bolge")
tesh = depo.secenekler("teshis_kod", "teshis")
with st.sidebar:
    st.subheader("Filtreler")
    yas_acik = st.checkbox("Yaşa göre filtrele")
    yas = st.slider("Yaş aralığı", 0, 90, (30, 60), step=5, disabled=not yas_acik)
    cinsiyet = st.selectbox("Cinsiyet", [None] + list(cins),
                            format_func=lambda kod: "Hepsi" if kod is None else cins[kod])
    bolge = st.selectbox("Anatomik bölge", [None] + list(bolg),
                         format_func=lambda kod: "Hepsi" if kod is None else bolg[kod])
    yalniz_bilinen = st.checkbox("Yalnızca teşhisi bilinen vakalar")
    teshisler = st.multiselect("Yalnızca şu teşhisler", list(tesh),
                               format_func=lambda kod: tesh[kod], placeholder="Seçiniz")
    k = st.radio("Sonuç sayısı", [5, 10, 20], index=1, horizontal=True)
    model = st.selectbox("Model", ["clip", "biomedclip"])
    alt = anlamli_alt_sinir(model)
    esik = st.slider("En düşük benzerlik", alt, 1.0, alt, 0.01,
                     key=f"esik_{model}",
                     help=f"Rastgele iki görüntünün ortalama benzerliği bu modelde {alt:.2f}; "
                          "bunun altındaki skorlar anlamlı bir benzerlik göstermez.")
    if alt == 0.0:
        st.caption("Model bilgi dosyası bulunamadı (veri/vektorler/), eşik 0'dan başlıyor.")

# --- Görüntü yükleme (FR-01, FR-20, FR-21, FR-23, NFR-27) ---
dosya = st.file_uploader("Lezyon görüntüsü (JPG/PNG, en fazla 10 MB)", type=["jpg", "jpeg", "png"])

# Yuklenen dosya degisince ya da kaldirilinca eski sonuclari sil
dosya_kimligi = None if dosya is None else dosya.file_id
if st.session_state.get("son_dosya") != dosya_kimligi:
    st.session_state.pop("sonuclar", None)
    st.session_state.pop("sorgu_id", None)
    st.session_state["son_dosya"] = dosya_kimligi

if dosya is not None:
    try:
        img = denetle(dosya.getvalue())         # Semiha'nin kalite denetimi; diske yazmaz
    except GoruntuHatasi as e:
        st.error(str(e))
        st.stop()
    st.image(img, caption="Sorgu görüntüsü", width=220)

    if st.button("Ara", type="primary"):
        filtre = Filtre(
            yas_min=yas[0] if yas_acik else None,
            yas_max=yas[1] if yas_acik else None,
            cinsiyet=cinsiyet,
            bolge=bolge,
            teshisler=teshisler,
            yalniz_bilinen=yalniz_bilinen,
            min_benzerlik=esik,
        )
        t0 = time.perf_counter()
        st.session_state["sonuclar"] = depo.ara(None, model, k, filtre)
        st.session_state["sure_ms"] = (time.perf_counter() - t0) * 1000
        st.session_state["sorgu_id"] = sorgu_kaydet(st.session_state["kullanici"]["id"])

# --- Sonuçlar (FR-03, FR-05, FR-30, FR-31, FR-33, FR-35, NFR-08) ---
sonuclar = st.session_state.get("sonuclar")
if sonuclar is not None:
    st.warning("Bu sistem teşhis koymaz, karar destek amaçlıdır.")
    st.caption(f"Yanıt süresi: {st.session_state['sure_ms']:.0f} ms · {len(sonuclar)} sonuç")

    if not sonuclar:
        st.info("Filtrelere uyan sonuç bulunamadı. Filtreleri genişletmeyi deneyin.")
        st.stop()

    df = pd.DataFrame([s.__dict__ for s in sonuclar])
    dagilim = df.groupby(["teshis", "kotu_huylu"]).size().reset_index(name="sayı")
    dagilim["tür"] = [
        "bilinmiyor" if t == "bilinmiyor" else ("kötü huylu" if kh else "iyi huylu")
        for t, kh in zip(dagilim["teshis"], dagilim["kotu_huylu"])
    ]
    st.plotly_chart(px.bar(
        dagilim, x="teshis", y="sayı", color="tür",
        color_discrete_map={"kötü huylu": "#d62728", "iyi huylu": "#1f77b4", "bilinmiyor": "lightgray"},
        labels={"teshis": "teşhis"}, title="Benzer vakaların teşhis dağılımı"))

    sutunlar = st.columns(5)
    for i, s in enumerate(sonuclar):
        with sutunlar[i % 5]:
            with st.container(border=True):
                st.image(str(VERI / s.dosya_yolu))
                etiket = " :red[● kötü huylu]" if s.kotu_huylu else ""
                st.markdown(f"**{i + 1}. {s.teshis}**{etiket}")
                st.caption(f"Benzerlik: {s.benzerlik:.2f}")
                yas_metni = f"{int(s.yas)} yaş" if s.yas is not None else "yaş bilinmiyor"
                st.write(f"{yas_metni} · {s.cinsiyet} · {s.bolge}")
                st.caption(s.goruntu_id)
    if st.button("Hastayla paylaş"):
        st.switch_page("sayfalar/paylasim.py")