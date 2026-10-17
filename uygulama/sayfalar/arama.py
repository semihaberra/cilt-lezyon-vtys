import streamlit as st
from kimlik import rol_gerekli

rol_gerekli("hekim")
st.title("Benzer vaka ara")
st.info("Arama ekranı bir sonraki adımda yapılacak.")