import sys
from pathlib import Path
import streamlit as st

# Proje kok klasorunu ekle: ileride veritabani/ ve goruntu_isleme/ modulleri import edilecek
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

st.set_page_config(page_title="DermaSearch", layout="wide")

kullanici = st.session_state.get("kullanici")

if kullanici is None:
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
                    st.Page("sayfalar/paylasim.py", title="Paylaşımlar")]
    elif kullanici["rol"] == "hasta":
         sayfalar = [st.Page("sayfalar/hasta_ozet.py", title="Paylaşılan sonuçlar"),
                     st.Page("sayfalar/bilgilendirme.py", title="Bilgilendirme")]
    else:
        sayfalar = [st.Page("sayfalar/yonetici.py", title="Yönetim")]

st.navigation(sayfalar).run()