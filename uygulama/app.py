import sys
from pathlib import Path
import streamlit as st

# Proje kok klasorunu ekle: ileride veritabani/ ve goruntu_isleme/ modulleri import edilecek
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sahte_hesap import HesapHatasi, kvkk_onay_durumu
from sahte_oturum import uygulama_baglantisi

st.set_page_config(page_title="DermaSearch", layout="wide")

kullanici = st.session_state.get("kullanici")
HESABIM = st.Page("sayfalar/hesabim.py", title="Hesabım")

if kullanici is None:
    if "davet" in st.query_params:               # e-postadaki davet baglantisi (FR-58)
        sayfalar = [st.Page("sayfalar/sifre_belirle.py", title="Şifre belirle")]
    else:
        sayfalar = [st.Page("sayfalar/giris.py", title="Giriş")]
else:
    with st.sidebar:
        st.markdown(f"**{kullanici['ad']}**  \nRol: {kullanici['rol']}")
        if st.button("Çıkış yap"):              # FR-16
            st.session_state.clear()
            st.rerun()

    if kullanici["rol"] == "hekim":              # FR-18
        sayfalar = [st.Page("sayfalar/arama.py", title="Benzer vaka ara"),
                    st.Page("sayfalar/gecmis.py", title="Geçmiş aramalar"),
                    st.Page("sayfalar/paylasim.py", title="Paylaşımlar"),
                    HESABIM]
    elif kullanici["rol"] == "hasta":
        # NFR-30: KVKK onayi vermemis hasta yalnizca onay sayfasini gorur (oturum basina bir kez sorulur)
        if "kvkk_onayli" not in st.session_state:
            try:
                with uygulama_baglantisi(kullanici["id"], "hasta") as baglanti:
                    st.session_state["kvkk_onayli"] = kvkk_onay_durumu(baglanti)
            except HesapHatasi:
                st.session_state["kvkk_onayli"] = False
        if st.session_state["kvkk_onayli"]:
            sayfalar = [st.Page("sayfalar/hasta_ozet.py", title="Paylaşılan sonuçlar"),
                        st.Page("sayfalar/bilgilendirme.py", title="Bilgilendirme"),
                        HESABIM]
        else:
            sayfalar = [st.Page("sayfalar/kvkk_onay.py", title="KVKK onayı")]
    else:
        sayfalar = [st.Page("sayfalar/yonetici.py", title="Yönetim"), HESABIM]

st.navigation(sayfalar).run()
