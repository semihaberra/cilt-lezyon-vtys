import streamlit as st
from kimlik import rol_gerekli

rol_gerekli("hasta")
st.title("Paylaşılan sonuçlar")
st.info("Hekiminizin sizinle paylaştığı özetler burada görünecek.")