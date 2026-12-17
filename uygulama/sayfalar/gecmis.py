"""Gecmis aramalar: hekim kendi aramalarini listeler, birini acip sonuclarini,
ilgili vaka isaretlerini ve geri bildirimini gorur; isterse hastayla paylasir."""
import pandas as pd
import streamlit as st

from kimlik import rol_gerekli
from vt import (VERI, VtHatasi, gecmis_sorgular, resim_yolu, rrf_sorgu_kaydet, sorgu_detayi,
                sorgu_kaydet, yeniden_ara)
from bilesenler import (MODEL_ADLARI, yerel, SIRALAMALAR, filtre_ozeti, sirala, kotu_huylu_ozeti,
                        sonuc_karti, ilgi_kutusu, ilgi_hatasi_goster, geri_bildirim_formu,
                        sonuc_tablosu, disa_aktar)

rol_gerekli("hekim")
hekim = st.session_state["kullanici"]


st.title("Geçmiş aramalar")
if "yeniden_arama_mesaji" in st.session_state:
    st.success(st.session_state.pop("yeniden_arama_mesaji"))

try:
    kayitlar = gecmis_sorgular(None, hekim["id"], limit=100)
except VtHatasi as e:
    st.error(f"Geçmiş aramalar yüklenemedi. {e}")
    st.stop()

if not kayitlar:
    st.info("Henüz arama yapmadınız. Aramalarınız burada listelenecek.")
    st.stop()

tablo = pd.DataFrame([{
    "Sorgu": f"#{r['sorgu_id']}",
    "Zaman": yerel(r["zaman"]).strftime("%d.%m.%Y %H:%M"),
    "Tür": "Metin" if r["filtreler"].get("sorgu_turu") == "metin" else "Görüntü",
    "Model": MODEL_ADLARI.get(r["filtreler"].get("model"), r["filtreler"].get("model")),
    "Sonuç": r["sonuc_sayisi"],
    "Süre (ms)": round(float(r["yanit_suresi_ms"] or 0)),
    "Filtreler": filtre_ozeti(r["filtreler"]),
} for r in kayitlar])

st.caption("Ayrıntısını görmek istediğiniz aramanın satırına tıklayın. En son 100 arama gösterilir.")
olay = st.dataframe(tablo, hide_index=True, width="stretch",
                    on_select="rerun", selection_mode="single-row")
secili = olay.selection.rows
if not secili:
    st.stop()

sorgu_id = kayitlar[secili[0]]["sorgu_id"]
try:
    detay = sorgu_detayi(None, sorgu_id, hekim["id"])
except VtHatasi as e:
    st.error(f"Bu arama açılamadı. {e}")
    st.stop()

st.subheader(f"Sorgu #{sorgu_id}")
st.caption(f"{filtre_ozeti(detay['sorgu']['filtreler'])} · veritabanı: "
           f"{detay['sorgu']['filtreler'].get('surum', 'pgvector')}")

# Yeniden arama: kayitli model, filtreler ve kayitli veritabani surumuyle; yeni kayit olusturur
if st.button("Bu aramayı yeniden çalıştır"):
    try:
        # Kayitli surumun deposu (pgvector ya da Qdrant) ve kayitli sorgu vektoru kullanilir
        sonuc = yeniden_ara(None, sorgu_id, hekim["id"])
        if sonuc["model"] == "rrf":         # iki vektor, ayni RRF sabiti ve aday sayisi
            yeni_id = rrf_sorgu_kaydet(None, hekim["id"], sonuc["filtre"], sonuc["sonuclar"],
                                       sonuc["yanit_suresi_ms"], sonuc["k"], sonuc["clip_vektoru"],
                                       sonuc["biomedclip_vektoru"],
                                       kaynak_goruntu_id=sonuc["kaynak_goruntu_id"],
                                       rrf_k=sonuc["rrf_k"], aday_sayisi=sonuc["aday_sayisi"],
                                       gruplu=sonuc["gruplu"], surum=sonuc["surum"])
        else:
            yeni_id = sorgu_kaydet(None, hekim["id"], sonuc["model"], sonuc["filtre"],
                                   sonuc["sonuclar"], sonuc["yanit_suresi_ms"], sonuc["k"],
                                   sorgu_vektoru=sonuc.get("vektor"),
                                   kaynak_goruntu_id=sonuc["kaynak_goruntu_id"],
                                   surum=sonuc["surum"], gruplu=sonuc["gruplu"],
                                   sorgu_turu=sonuc.get("sorgu_turu", "goruntu"))
    except VtHatasi as e:
        st.error(f"Arama yeniden çalıştırılamadı. {e}")
    else:
        st.session_state["yeniden_arama_mesaji"] = (
            f"Sorgu #{sorgu_id} yeniden çalıştırıldı ve #{yeni_id} olarak kaydedildi "
            f"({len(sonuc['sonuclar'])} sonuç, veritabanı: {sonuc['surum']}). "
            "Tablonun en üstünde; görmek için satırına tıklayın.")
        st.rerun()
st.warning("Bu sistem teşhis koymaz, karar destek amaçlıdır.")
ilgi_hatasi_goster()

sonuclar = detay["sonuclar"]
if not sonuclar:
    st.info("Bu aramada filtrelere uyan sonuç yoktu.")
else:
    kotu_huylu_ozeti(sonuclar)
    secim = st.selectbox("Sırala", SIRALAMALAR, key="gecmis_siralama")
    kaynak_goruntu = detay["sorgu"]["kaynak_goruntu_id"]
    sorgu_resmi = resim_yolu(hekim["id"], kaynak_goruntu) if kaynak_goruntu else None
    if detay["sorgu"]["filtreler"].get("sorgu_turu") == "metin":
        st.caption("Metin araması (CLIP). Yazılan metin saklanmaz; yeniden çalıştırmada kayıtlı "
                   "metin vektörü kullanılır.")
    elif sorgu_resmi:
        st.caption(f"Sorgu görüntüsü veri setinden seçildi: {kaynak_goruntu}. "
                   "'Büyüt' ile sonuçla yan yana karşılaştırabilirsiniz.")
    elif kaynak_goruntu:
        st.caption(f"Sorgu görüntüsü veri setinden seçildi: {kaynak_goruntu} "
                   "(dosyası bu bilgisayarda bulunamadı).")
    else:
        st.caption("Yüklenen sorgu görüntüsü saklanmadığı için burada yalnızca sonucun büyük görünümü açılır.")
    sutunlar = st.columns(5)
    for i, s in enumerate(sirala(sonuclar, secim)):
        with sutunlar[i % 5]:
            with st.container(border=True):
                sonuc_karti(s, str(VERI / s["dosya_yolu"]), sorgu_resmi, anahtar=f"gecmis_{sorgu_id}")
                ilgi_kutusu(sorgu_id, hekim["id"], s["goruntu_id"], s["ilgili_mi"])
    disa_aktar(sonuc_tablosu(sonuclar), f"arama_sonuclari_{sorgu_id}")   # FR-36

st.divider()
geri_bildirim_formu(sorgu_id, hekim["id"], detay["geri_bildirim"])
if sonuclar and st.button("Hastayla paylaş"):
    st.session_state["paylasilacak"] = {"sorgu_id": sorgu_id, "sonuc_sayisi": len(sonuclar)}
    st.switch_page("sayfalar/paylasim.py")
