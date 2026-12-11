"""Hasta ozet ekrani (FR-59, NFR-28): hasta yalnizca hekim notunu ve kontrol onerisini gorur."""
import streamlit as st

from kimlik import rol_gerekli
from sahte_paylasim import hasta_paylasimlari, kullanici_adi

rol_gerekli("hasta")
hasta = st.session_state["kullanici"]

st.title("Paylaşılan sonuçlar")
st.warning("Bu sistem teşhis koymaz, karar destek amaçlıdır. Sorularınız için hekiminize başvurun.")

liste = hasta_paylasimlari(hasta["id"])
if not liste:
    st.info("Hekiminizin sizinle paylaştığı bir sonuç henüz yok.")
for p in liste:
    with st.container(border=True):
        st.markdown(f"**{kullanici_adi(p.hekim_id)}** · {p.paylasim_zamani:%d.%m.%Y}")
        st.write(p.hekim_notu or "Hekiminiz not eklemedi.")
        if p.kontrol_onerisi:
            st.markdown(f"**Kontrol önerisi:** {p.kontrol_onerisi}")
