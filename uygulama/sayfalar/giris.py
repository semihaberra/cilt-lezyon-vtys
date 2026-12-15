import streamlit as st
from kimlik import giris_yap, GirisHatasi

st.title("DermaSearch")
st.caption("Cilt lezyonları için benzer vaka arama ve karar destek sistemi")

with st.form("giris_formu"):
    eposta = st.text_input("E-posta")
    sifre = st.text_input("Şifre", type="password")
    gonder = st.form_submit_button("Giriş yap")

if gonder:
    try:
        st.session_state["kullanici"] = giris_yap(eposta, sifre)
        st.rerun()
    except GirisHatasi as e:
        st.error(str(e))

# FR-65: Google ile giriş. Yalnızca sistemde hesabı olanlar girebilir.
st.divider()
st.caption("veya")
st.button("Google ile giriş yap", on_click=st.login)