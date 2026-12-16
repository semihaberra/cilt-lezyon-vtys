"""Benzer vaka arama (FR-01 - FR-05, FR-20 - FR-36, FR-69).
Sorgu: yuklenen goruntu, veri setindeki bir goruntu (FR-28) ya da metin aciklamasi (FR-29).
Model: CLIP, BiomedCLIP ya da ikisinin siralamalarinin RRF ile birlestirilmesi."""
import json
import logging
import time
from dataclasses import asdict

import pandas as pd
import plotly.express as px
import streamlit as st

from bilesenler import (SIRALAMALAR, MODEL_ADLARI, disa_aktar, geri_bildirim_formu,
                        ilgi_hatasi_goster, ilgi_kutusu, kotu_huylu_ozeti, sirala, sonuc_karti,
                        sonuc_tablosu)
from goruntu_isleme.kalite import GoruntuHatasi, denetle
from kimlik import rol_gerekli
from vt import (VERI, Filtre, VtHatasi, ara, asil_goruntu, kayitli_vektor, metinle_ara, rrf_ara,
                rrf_sorgu_kaydet, secenekler, sorgu_detayi, sorgu_kaydet, uygulama_baglantisi,
                vektor_veritabani_oku, veri_seti_kaydi, yuklenen_vektor)

rol_gerekli("hekim")
hekim = st.session_state["kullanici"]
gunluk = logging.getLogger("dermasearch")

KAYNAKLAR = ["Görüntü yükle", "Veri setinden seç", "Metinle ara"]


@st.cache_data
def anlamli_alt_sinir(model):
    """FR-26: Rastgele iki görüntünün ortalama benzerliği; bunun altı anlamlı değil.
    Değer Semiha'nın vektorler_<model>.json dosyasından okunur."""
    yol = VERI / "vektorler" / f"vektorler_{model}.json"
    try:
        bilgi = json.loads(yol.read_text(encoding="utf-8"))
        return round(bilgi["dogrulama"]["rastgele_ciftler_ortalama_benzerlik"], 2)
    except (FileNotFoundError, KeyError):
        return 0.0


def kart_listesi(sonuclar):
    """Arama sonuclarini (Sonuc ya da RrfSonuc) kart sozluklerine cevirir; 'sira' benzerlik/RRF sirasi."""
    kartlar = []
    for i, s in enumerate(sonuclar, start=1):
        if hasattr(s, "rrf_skoru"):
            kart = {**asdict(s.sonuc), "rrf_skoru": s.rrf_skoru,
                    "clip_sirasi": s.clip_sirasi, "biomedclip_sirasi": s.biomedclip_sirasi,
                    "clip_benzerlik": s.clip_benzerlik, "biomedclip_benzerlik": s.biomedclip_benzerlik}
        else:
            kart = asdict(s)
        kart["sira"] = i
        kartlar.append(kart)
    return kartlar


def sorgu_vektoru(model_adi):
    """Veri setinden secildiyse kayitli vektor (FR-28), yuklendiyse ayni modelle uretilir (FR-02)."""
    if kaynak_goruntu is not None:
        vektor = kayitli_vektor(hekim["id"], kaynak_goruntu, model_adi)
        if vektor is None:
            raise VtHatasi("Bu görüntünün kayıtlı vektörü bulunamadı.")
        return vektor
    with st.spinner(f"Görüntü {MODEL_ADLARI[model_adi]} ile vektöre dönüştürülüyor "
                    "(ilk aramada model yüklenir)..."):
        return yuklenen_vektor(model_adi, img)


st.title("Benzer vaka ara")

# Sorgu turu once secilir: filtrelerin varsayilanlari buna gore degisir (metin aramasi)
kaynak = st.radio("Sorgu", KAYNAKLAR, horizontal=True)
metin_modu = kaynak == "Metinle ara"

# --- Filtreler (FR-04, FR-24 - FR-27): ekranda Turkce ad, filtrede kod ---
try:
    cins = secenekler(hekim["id"], "cinsiyet_kod", "cinsiyet")
    bolg = secenekler(hekim["id"], "bolge_kod", "bolge")
    tesh = secenekler(hekim["id"], "teshis_kod", "teshis")
except VtHatasi as e:
    st.error(str(e))
    st.stop()
with st.sidebar:
    st.subheader("Filtreler")
    yas_acik = st.checkbox("Yaşa göre filtrele")
    yas = st.slider("Yaş aralığı", 0, 90, (30, 60), step=5, disabled=not yas_acik)
    cinsiyet = st.selectbox("Cinsiyet", [None] + list(cins),
                            format_func=lambda kod: "Hepsi" if kod is None else cins[kod])
    bolge = st.selectbox("Anatomik bölge", [None] + list(bolg),
                         format_func=lambda kod: "Hepsi" if kod is None else bolg[kod])
    # Metin aramasinda varsayilan acik (Berra): teshissiz vakalar metinle eslesmede gurultu yaratir
    yalniz_bilinen = st.checkbox("Yalnızca teşhisi bilinen vakalar", value=metin_modu,
                                 key=f"yalniz_bilinen_{'metin' if metin_modu else 'goruntu'}")
    teshisler = st.multiselect("Yalnızca şu teşhisler", list(tesh),
                               format_func=lambda kod: tesh[kod], placeholder="Seçiniz")
    k = st.radio("Sonuç sayısı", [5, 10, 20], index=1, horizontal=True)
    if metin_modu:
        model = "clip"
        st.caption("Metin araması yalnızca CLIP modeliyle yapılır.")
    else:
        model = st.selectbox("Model", list(MODEL_ADLARI), format_func=MODEL_ADLARI.get,
                             help="RRF: iki modelin sıralamaları birleştirilir; iki modelin de üst "
                                  "sıralarda bulduğu vakalar öne çıkar.")
    if metin_modu or model == "rrf":
        # Metin-gorsel benzerlikleri gorsel-gorsel olceginde degil; RRF'de iki modelin olcegi farkli
        esik = None
        st.caption("Bu aramada en düşük benzerlik eşiği uygulanmaz.")
    else:
        alt = anlamli_alt_sinir(model)
        esik = st.slider("En düşük benzerlik", alt, 1.0, alt, 0.01,
                         key=f"esik_{model}",
                         help=f"Rastgele iki görüntünün ortalama benzerliği bu modelde {alt:.2f}; "
                              "bunun altındaki skorlar anlamlı bir benzerlik göstermez.")
        if alt == 0.0:
            st.caption("Model bilgi dosyası bulunamadı (veri/vektorler/), eşik 0'dan başlıyor.")

# --- Sorgu girisi (FR-01, FR-20, FR-21, FR-23, FR-28, FR-29, NFR-27) ---
img = None                  # sorgu goruntusu (yuklenen resim ya da veri setindeki dosyanin yolu)
kaynak_goruntu = None       # veri setinden secildiyse goruntu kimligi
metin = ""
haric_lezyon = haric_hasta = None

if kaynak == "Görüntü yükle":
    dosya = st.file_uploader("Lezyon görüntüsü (JPG/PNG, en fazla 10 MB)", type=["jpg", "jpeg", "png"])
    sorgu_anahtari = None if dosya is None else dosya.file_id
elif kaynak == "Veri setinden seç":
    secilen = st.text_input("Görüntü kimliği", placeholder="ör. ISIC_0015719").strip()
    sorgu_anahtari = f"veri:{secilen}" if secilen else None
else:
    metin = st.text_input("Aradığınız görüntüyü tarif edin",
                          placeholder="ör. 'melanomun dermoskopi görüntüsü'").strip()
    st.caption("Kısa anahtar kelimeler yerine tam bir cümle yazın. Metin aramaları geçmişe "
               "kaydedilmez.")
    sorgu_anahtari = f"metin:{metin}" if metin else None

# Sorgu degisince ya da kaldirilinca eski sonuclari sil
if st.session_state.get("son_dosya") != sorgu_anahtari:
    for anahtar in ("sonuclar", "sorgu_id", "kaydedilmez"):
        st.session_state.pop(anahtar, None)
    st.session_state["son_dosya"] = sorgu_anahtari

if kaynak == "Görüntü yükle" and dosya is not None:
    try:
        img = denetle(dosya.getvalue())         # Semiha'nin kalite denetimi; diske yazmaz
    except GoruntuHatasi as e:
        st.error(str(e))
        st.stop()
elif kaynak == "Veri setinden seç" and secilen:
    try:
        kimlik, kayit = veri_seti_kaydi(hekim["id"], secilen)
    except VtHatasi as e:
        st.error(str(e))
        st.stop()
    if kayit is None:
        st.error(f"Veri setinde \"{secilen}\" kimlikli bir görüntü bulunamadı. Kimliği kontrol edin.")
        st.stop()
    # Kopya secildiyse arama asil goruntuyle yapilir; yoksa asil goruntu 1,00 benzerlikle
    # ilk sonuc olarak gelir (kopyalarin isaretlenme amaci bunu onlemek)
    secilen_kimlik, secilen_kayit = kimlik, kayit
    try:
        kimlik, kayit, gecilen = asil_goruntu(hekim["id"], kimlik, kayit)
    except VtHatasi as e:
        st.error(str(e))
        st.stop()
    if gecilen:
        st.info(f"{secilen_kimlik} görüntüsü veri setinde {kimlik} görüntüsünün kopyası olarak "
                f"işaretli; arama asıl görüntüyle ({kimlik}) yapıldı.")
    if kayit["kopya_mi"]:
        # Asil goruntuye ulasilamadi: aramada asil goruntu 1,00 benzerlikle ilk sonuc olurdu
        st.error("Bu görüntü veri setinde kopya olarak işaretli ve asıl görüntüsüne ulaşılamadı; "
                 "yanıltıcı sonuç vermemesi için bu görüntüyle arama yapılamıyor. "
                 "Başka bir görüntü seçin.")
        st.stop()
    if not kayit["dosya_var"]:
        st.error("Bu görüntünün dosyası bu bilgisayarda bulunamadı.")
        st.stop()
    img = str(VERI / kayit["dosya_yolu"])
    kaynak_goruntu = kimlik
    # Ayni lezyonun ve ayni hastanin diger goruntuleri sonuclara girmez; yoksa sistem
    # ayni lezyonun baska cekimini "en benzer vaka" olarak getirir.
    haric_lezyon = kayit["lezyon_id"]
    haric_hasta = kayit["hasta_id"]       # HAM10000'de hasta kimligi yok (None)
    st.caption("Aynı lezyonun ve aynı hastanın diğer görüntüleri sonuçlara dahil edilmez.")

if img is not None:
    st.image(img, caption=f"Sorgu görüntüsü{' · ' + kaynak_goruntu if kaynak_goruntu else ''}",
             width=220)

if (img is not None or metin) and st.button("Ara", type="primary"):
    # FR-69: yoneticinin sectigi veritabani her aramada yeniden okunur
    try:
        with uygulama_baglantisi(hekim["id"], "hekim") as baglanti:
            surum = vektor_veritabani_oku(baglanti)
    except VtHatasi as e:
        st.error(str(e))
        st.stop()
    filtre = Filtre(
        yas_min=yas[0] if yas_acik else None,
        yas_max=yas[1] if yas_acik else None,
        cinsiyet=cinsiyet,
        bolge=bolge,
        teshisler=teshisler,
        yalniz_bilinen=yalniz_bilinen,
        min_benzerlik=esik,
        haric_lezyon=haric_lezyon,
        haric_hasta=haric_hasta,
    )
    try:
        if metin_modu:
            t0 = time.perf_counter()
            with st.spinner("Metin vektöre dönüştürülüp aranıyor (ilk aramada model yüklenir)..."):
                sonuclar = metinle_ara(hekim["id"], surum, metin, k, filtre)
            sure_ms = (time.perf_counter() - t0) * 1000
        elif model == "rrf":
            clip_v, biomed_v = sorgu_vektoru("clip"), sorgu_vektoru("biomedclip")
            t0 = time.perf_counter()
            sonuclar = rrf_ara(hekim["id"], surum, clip_v, biomed_v, k, filtre)
            sure_ms = (time.perf_counter() - t0) * 1000
        else:
            vektor = sorgu_vektoru(model)
            t0 = time.perf_counter()
            sonuclar = ara(hekim["id"], surum, vektor, model, k, filtre)
            sure_ms = (time.perf_counter() - t0) * 1000
    except VtHatasi as e:
        st.error(str(e))
        st.stop()
    except Exception as e:          # model yuklenemedi (paket/indirme sorunu)
        gunluk.error("sorgu vektoru uretilemedi (%s)", type(e).__name__)
        st.error("Sorgu vektöre dönüştürülemedi. Model yüklenemedi; internet bağlantısını ve "
                 "kurulu paketleri kontrol edin.")
        st.stop()

    st.session_state["sonuclar"] = kart_listesi(sonuclar)
    st.session_state["sure_ms"] = sure_ms
    st.session_state["surum"] = surum
    st.session_state["sorgu_modeli"] = model
    st.session_state["kaydedilmez"] = metin_modu
    # Arama ve sonuclari kaydedilir (gecmis, geri bildirim ve paylasim bu kayda baglanir).
    # Metin sorgulari kaydedilmez: sorgu tablosunda metin sorgusu icin alan yok.
    st.session_state["sorgu_id"] = None
    if not metin_modu:
        try:
            if model == "rrf":
                st.session_state["sorgu_id"] = rrf_sorgu_kaydet(
                    None, hekim["id"], filtre, sonuclar, sure_ms, k, clip_v, biomed_v,
                    kaynak_goruntu_id=kaynak_goruntu, surum=surum)
            else:
                st.session_state["sorgu_id"] = sorgu_kaydet(
                    None, hekim["id"], model, filtre, sonuclar, sure_ms, k, sorgu_vektoru=vektor,
                    kaynak_goruntu_id=kaynak_goruntu, surum=surum)
        except (ValueError, PermissionError, VtHatasi):
            gunluk.warning("arama kaydedilemedi")

# --- Sonuçlar (FR-03, FR-05, FR-30, FR-31, FR-33, FR-35, NFR-08) ---
kartlar = st.session_state.get("sonuclar")
if kartlar is not None:
    st.warning("Bu sistem teşhis koymaz, karar destek amaçlıdır.")
    st.caption(f"Yanıt süresi: {st.session_state['sure_ms']:.0f} ms · {len(kartlar)} sonuç · "
               f"model: {MODEL_ADLARI.get(st.session_state.get('sorgu_modeli'), '?')} · "
               f"veritabanı: {st.session_state.get('surum', 'pgvector')}")

    if not kartlar:
        st.info("Filtrelere uyan sonuç bulunamadı. Filtreleri genişletmeyi deneyin.")
        st.stop()

    df = pd.DataFrame(kartlar)
    dagilim = df.groupby(["teshis", "kotu_huylu"]).size().reset_index(name="sayı")
    dagilim["tür"] = [
        "bilinmiyor" if t == "bilinmiyor" else ("kötü huylu" if kh else "iyi huylu")
        for t, kh in zip(dagilim["teshis"], dagilim["kotu_huylu"])
    ]
    st.plotly_chart(px.bar(
        dagilim, x="teshis", y="sayı", color="tür",
        color_discrete_map={"kötü huylu": "#d62728", "iyi huylu": "#1f77b4", "bilinmiyor": "lightgray"},
        labels={"teshis": "teşhis"}, title="Benzer vakaların teşhis dağılımı"))

    sorgu_id = st.session_state.get("sorgu_id")
    if st.session_state.get("kaydedilmez"):
        st.info("Metinle yapılan aramalar kaydedilmez; geri bildirim ve paylaşım bu arama için "
                "kullanılamaz.")
    elif sorgu_id is None:
        st.warning("Arama kaydedilemedi; geri bildirim ve paylaşım bu arama için kullanılamıyor.")
    ilgi_hatasi_goster()

    # Kartlar: benzerlik sirasi 'sira' alaninda tutulur, hekim baska bir siraya gore dizebilir (FR-30)
    kotu_huylu_ozeti(kartlar)
    secim = st.selectbox("Sırala", SIRALAMALAR, key="arama_siralama")
    sorgu_resmi = img

    sutunlar = st.columns(5)
    for i, s in enumerate(sirala(kartlar, secim)):
        with sutunlar[i % 5]:
            with st.container(border=True):
                sonuc_karti(s, str(VERI / s["dosya_yolu"]), sorgu_resmi, anahtar="arama")
                if sorgu_id is not None:
                    ilgi_kutusu(sorgu_id, hekim["id"], s["goruntu_id"])

    disa_aktar(sonuc_tablosu(kartlar), f"arama_sonuclari_{sorgu_id or 'kayitsiz'}")   # FR-36

    if sorgu_id is not None:
        st.divider()
        try:
            mevcut = sorgu_detayi(None, sorgu_id, hekim["id"])["geri_bildirim"]
        except VtHatasi:
            mevcut = None
        geri_bildirim_formu(sorgu_id, hekim["id"], mevcut)
        if st.button("Hastayla paylaş"):
            st.session_state["paylasilacak"] = {"sorgu_id": sorgu_id, "sonuc_sayisi": len(kartlar)}
            st.switch_page("sayfalar/paylasim.py")
