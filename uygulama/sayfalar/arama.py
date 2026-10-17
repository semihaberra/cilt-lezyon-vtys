import io
import time
import pandas as pd
import plotly.express as px
import streamlit as st
from PIL import Image
from kimlik import rol_gerekli
from sahte_depo import SahteDepo, Filtre, VERI

rol_gerekli("hekim")

@st.cache_resource
def depo_getir():
    return SahteDepo()              # ileride: depo_olustur()

depo = depo_getir()
st.title("Benzer vaka ara")

# --- Filtreler (FR-04, FR-24 - FR-27) ---
with st.sidebar:
    st.subheader("Filtreler")
    yas_acik = st.checkbox("Yaşa göre filtrele")
    yas = st.slider("Yaş aralığı", 0, 90, (30, 60), step=5, disabled=not yas_acik)
    cinsiyet = st.selectbox("Cinsiyet", ["Hepsi"] + depo.secenekler("cinsiyet"))
    bolge = st.selectbox("Anatomik bölge", ["Hepsi"] + depo.secenekler("bolge"))
    yalniz_bilinen = st.checkbox("Yalnızca teşhisi bilinen vakalar")
    teshisler = st.multiselect("Yalnızca şu teşhisler", depo.secenekler("teshis"), placeholder="Seçiniz")
    k = st.radio("Sonuç sayısı", [5, 10, 20], index=1, horizontal=True)
    esik = st.slider("En düşük benzerlik", 0.0, 1.0, 0.0, 0.05)
    model = st.selectbox("Model", ["clip", "biomedclip"])

# --- Görüntü yükleme (FR-01, FR-20, FR-21, FR-23, NFR-27) ---
dosya = st.file_uploader("Lezyon görüntüsü (JPG/PNG, en fazla 10 MB)", type=["jpg", "jpeg", "png"])

if dosya is not None:
    veri = dosya.getvalue()                     # yalnizca bellekte; diske yazilmiyor
    # GECICI: Semiha'nin kalite denetimi birlesince denetle(veri) kullanilacak
    if len(veri) > 10 * 1024 * 1024:
        st.error("Dosya 10 MB'tan büyük. Daha küçük bir görüntü yükleyin.")
        st.stop()
    try:
        img = Image.open(io.BytesIO(veri)).convert("RGB")
    except Exception:
        st.error("Dosya bozuk ya da geçerli bir görüntü değil.")
        st.stop()
    st.image(img, caption="Sorgu görüntüsü", width=220)

    if st.button("Ara", type="primary"):
        filtre = Filtre(
            yas_min=yas[0] if yas_acik else None,
            yas_max=yas[1] if yas_acik else None,
            cinsiyet=None if cinsiyet == "Hepsi" else cinsiyet,
            bolge=None if bolge == "Hepsi" else bolge,
            teshisler=teshisler,
            yalniz_bilinen=yalniz_bilinen,
            min_benzerlik=esik,
        )
        t0 = time.perf_counter()
        st.session_state["sonuclar"] = depo.ara(None, model, k, filtre)
        st.session_state["sure_ms"] = (time.perf_counter() - t0) * 1000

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
        "bilinmiyor" if t == "bilinmiyor" else ("kötü huylu" if k else "iyi huylu")
        for t, k in zip(dagilim["teshis"], dagilim["kotu_huylu"])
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