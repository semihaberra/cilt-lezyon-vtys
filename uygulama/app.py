import sys
from pathlib import Path
import streamlit as st
from kimlik import google_ile_giris, GirisHatasi
# Proje kok klasorunu ekle: ileride veritabani/ ve goruntu_isleme/ modulleri import edilecek
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sahte_hesap import HesapHatasi, kvkk_onay_durumu
from sahte_oturum import uygulama_baglantisi

st.set_page_config(page_title="DermaSearch", layout="wide")

kullanici = st.session_state.get("kullanici")
HESABIM = st.Page("sayfalar/hesabim.py", title="Hesabım")
RAPORLAR = st.Page("sayfalar/raporlar.py", title="Raporlar")      # FR-09

# FR-65: Google kimliği doğruladıktan sonra st.user dolu gelir;
# e-posta kendi kullanıcı listemizde aranır, normal girişle aynı oturum kurulur.
if kullanici is None and st.user.is_logged_in:
    try:
        kullanici = google_ile_giris(dict(st.user))
        st.session_state["kullanici"] = kullanici
    except GirisHatasi as e:
        st.error(str(e))
        st.button("Başka bir hesapla dene", on_click=st.logout)
        st.stop()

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
            if st.user.is_logged_in:
                # Google ile girildiyse: st.logout() çerezi siler ve oturumu kendisi yeniden başlatır.
                # Ardından st.rerun() çağrılmamalı; çağrılırsa çıkış isteği gönderilmeden iptal olur.
                st.logout()
            else:
                st.rerun()

    if kullanici["rol"] == "hekim":              # FR-18
        sayfalar = [st.Page("sayfalar/arama.py", title="Benzer vaka ara"),
                    st.Page("sayfalar/gecmis.py", title="Geçmiş aramalar"),
                    st.Page("sayfalar/paylasim.py", title="Paylaşımlar"),
                    RAPORLAR, HESABIM]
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
        sayfalar = [st.Page("sayfalar/yonetici.py", title="Yönetim"), RAPORLAR, HESABIM]

st.navigation(sayfalar).run()