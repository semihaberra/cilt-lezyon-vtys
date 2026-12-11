"""Arama ve gecmis ekranlarinin ortak parcalari: sonuc karti, ilgili vaka isareti,
geri bildirim formu, filtre ozeti."""
import streamlit as st

from goruntu_isleme.sozlukler import bolge_tr, cinsiyet_tr, teshis_tr
from sahte_sorgu import geri_bildirim_kaydet, sonuc_ilgisi_guncelle

MODEL_ADLARI = {"clip": "CLIP", "biomedclip": "BiomedCLIP"}


def filtre_ozeti(f):
    """Kayitli filtre sozlugunu (kodlar) kisa Turkce metne cevirir."""
    parcalar = [MODEL_ADLARI.get(f.get("model"), f.get("model") or "?"), f"{f.get('k')} sonuç"]
    if f.get("yas_min") is not None:
        parcalar.append(f"yaş {f['yas_min']}–{f['yas_max']}")
    if f.get("cinsiyet"):
        parcalar.append(cinsiyet_tr.get(f["cinsiyet"], f["cinsiyet"]))
    if f.get("bolge"):
        parcalar.append(bolge_tr.get(f["bolge"], f["bolge"]))
    if f.get("teshisler"):
        parcalar.append(", ".join(teshis_tr.get(t, t) for t in f["teshisler"]))
    if f.get("yalniz_bilinen"):
        parcalar.append("yalnızca teşhisi bilinenler")
    if f.get("min_benzerlik"):
        parcalar.append(f"benzerlik ≥ {f['min_benzerlik']:.2f}")
    return " · ".join(parcalar)


def ilgi_kutusu(sorgu_id, hekim_id, goruntu_id, mevcut=None):
    """Hekim bir sonucu 'ilgili vaka' olarak isaretler; degisince hemen kaydedilir."""
    anahtar = f"ilgili_{sorgu_id}_{goruntu_id}"

    def kaydet():
        try:
            sonuc_ilgisi_guncelle(None, sorgu_id, hekim_id, goruntu_id, st.session_state[anahtar])
        except (ValueError, PermissionError):
            st.session_state["ilgi_hatasi"] = True

    if anahtar not in st.session_state:
        st.session_state[anahtar] = bool(mevcut)
    st.checkbox("İlgili vaka", key=anahtar, on_change=kaydet)


def ilgi_hatasi_goster():
    if st.session_state.pop("ilgi_hatasi", False):
        st.error("İşaret kaydedilemedi. Lütfen tekrar deneyin.")


def sonuc_karti(sira, goruntu_id, teshis, kotu_huylu, benzerlik, yas, cinsiyet, bolge, resim_yolu):
    st.image(resim_yolu)
    etiket = " :red[● kötü huylu]" if kotu_huylu else ""
    st.markdown(f"**{sira}. {teshis}**{etiket}")
    st.caption(f"Benzerlik: {benzerlik:.2f}")
    yas_metni = f"{int(yas)} yaş" if yas is not None else "yaş bilinmiyor"
    st.write(f"{yas_metni} · {cinsiyet} · {bolge}")
    st.caption(goruntu_id)


def geri_bildirim_formu(sorgu_id, hekim_id, mevcut=None):
    """Arama faydali oldu mu? Sorgu basina tek kayit; yeniden gonderilirse guncellenir."""
    with st.form(f"geri_bildirim_{sorgu_id}"):
        st.markdown("**Bu arama işinize yaradı mı?**")
        varsayilan = None if mevcut is None else (0 if mevcut["faydali_mi"] else 1)
        secim = st.radio("Faydalı mı?", ["Evet", "Hayır"], index=varsayilan,
                         horizontal=True, label_visibility="collapsed")
        yorum = st.text_area("Yorum (isteğe bağlı)", value=(mevcut or {}).get("yorum") or "",
                             max_chars=1000)
        gonder = st.form_submit_button("Geri bildirimi kaydet")
    if st.session_state.pop(f"gb_kaydedildi_{sorgu_id}", False):
        st.success("Geri bildiriminiz kaydedildi.")
    if gonder:
        if secim is None:
            st.warning("Lütfen Evet veya Hayır seçin.")
            return
        try:
            geri_bildirim_kaydet(None, sorgu_id, hekim_id, secim == "Evet", yorum.strip() or None)
        except (ValueError, PermissionError):
            st.error("Geri bildirim kaydedilemedi. Lütfen tekrar deneyin.")
            return
        # Formun kayitli degerle yeniden cizilmesi icin sayfa yenilenir
        st.session_state[f"gb_kaydedildi_{sorgu_id}"] = True
        st.rerun()
