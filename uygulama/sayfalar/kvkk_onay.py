"""Ilk giriste KVKK onayi (NFR-30): onay vermemis hasta, onay verene kadar yalnizca bu sayfayi gorur.
(Davetli hastalar onayi sifre belirlerken verir; bu sayfa onlara gosterilmez.)"""
import streamlit as st

from kimlik import rol_gerekli
from kvkk_metni import ACIK_RIZA, AYDINLATMA_METNI
from sahte_hesap import HesapHatasi, kvkk_onayla
from sahte_oturum import uygulama_baglantisi

rol_gerekli("hasta")
hasta = st.session_state["kullanici"]

st.title("Kişisel verilerinizin işlenmesi")
st.info("Sistemi kullanmaya başlamadan önce aşağıdaki aydınlatma metnini okuyup onaylamanız gerekiyor.")
st.markdown(AYDINLATMA_METNI)

riza = st.checkbox(ACIK_RIZA)
if st.button("Onayla ve devam et", type="primary", disabled=not riza):
    try:
        with uygulama_baglantisi(hasta["id"], "hasta") as baglanti:
            kvkk_onayla(baglanti)       # zaten onaylanmissa False doner; ikisi de devam demek
    except HesapHatasi as e:
        st.error(str(e))
    else:
        st.session_state["kvkk_onayli"] = True
        st.rerun()

st.caption("Onay vermek istemiyorsanız soldaki \"Çıkış yap\" düğmesiyle çıkabilirsiniz; onay "
           "verilmeden paylaşılan sonuçlar gösterilemez.")
