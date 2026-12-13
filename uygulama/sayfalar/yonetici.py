import streamlit as st
from kimlik import rol_gerekli

rol_gerekli("yonetici")
st.title("Yönetim")
st.info("Yönetici ekranı bir sonraki adımlarda yapılacak.")