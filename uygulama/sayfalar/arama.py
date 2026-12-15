import time
import pandas as pd
import plotly.express as px
import streamlit as st
import json
from dataclasses import asdict
from kimlik import rol_gerekli
from sahte_depo import SahteDepo, Filtre, VERI
from sahte_sorgu import sorgu_kaydet, sorgu_detayi
from veri_seti import asil_goruntu, veri_seti_kaydi
from sahte_ayar import AyarHatasi, vektor_veritabani_oku
from sahte_oturum import uygulama_baglantisi
from bilesenler import (SIRALAMALAR, sirala, kotu_huylu_ozeti, sonuc_karti, ilgi_kutusu,
                        ilgi_hatasi_goster, geri_bildirim_formu, sonuc_tablosu, disa_aktar)
from goruntu_isleme.kalite import denetle, GoruntuHatasi

rol_gerekli("hekim")
hekim = st.session_state["kullanici"]

@st.cache_resource
def depo_getir():
    return SahteDepo()              # ileride: depo_olustur()

depo = depo_getir()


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
st.title("Benzer vaka ara")

# --- Filtreler (FR-04, FR-24 - FR-27): ekranda Turkce ad, filtrede kod ---
cins = depo.secenekler("cinsiyet_kod", "cinsiyet")
bolg = depo.secenekler("bolge_kod", "bolge")
tesh = depo.secenekler("teshis_kod", "teshis")
with st.sidebar:
    st.subheader("Filtreler")
    yas_acik = st.checkbox("Yaşa göre filtrele")
    yas = st.slider("Yaş aralığı", 0, 90, (30, 60), step=5, disabled=not yas_acik)
    cinsiyet = st.selectbox("Cinsiyet", [None] + list(cins),
                            format_func=lambda kod: "Hepsi" if kod is None else cins[kod])
    bolge = st.selectbox("Anatomik bölge", [None] + list(bolg),
                         format_func=lambda kod: "Hepsi" if kod is None else bolg[kod])
    yalniz_bilinen = st.checkbox("Yalnızca teşhisi bilinen vakalar")
    teshisler = st.multiselect("Yalnızca şu teşhisler", list(tesh),
                               format_func=lambda kod: tesh[kod], placeholder="Seçiniz")
    k = st.radio("Sonuç sayısı", [5, 10, 20], index=1, horizontal=True)
    model = st.selectbox("Model", ["clip", "biomedclip"])
    alt = anlamli_alt_sinir(model)
    esik = st.slider("En düşük benzerlik", alt, 1.0, alt, 0.01,
                     key=f"esik_{model}",
                     help=f"Rastgele iki görüntünün ortalama benzerliği bu modelde {alt:.2f}; "
                          "bunun altındaki skorlar anlamlı bir benzerlik göstermez.")
    if alt == 0.0:
        st.caption("Model bilgi dosyası bulunamadı (veri/vektorler/), eşik 0'dan başlıyor.")

# --- Görüntü yükleme (FR-01, FR-20, FR-21, FR-23, NFR-27) ---
# Sorgu goruntusu: yuklenen dosya (FR-01) ya da veri setindeki bir goruntunun kimligi (FR-28)
kaynak = st.radio("Sorgu görüntüsü", ["Görüntü yükle", "Veri setinden seç"], horizontal=True)
img = None                  # sorgu goruntusu (yuklenen resim ya da veri setindeki dosyanin yolu)
kaynak_goruntu = None       # veri setinden secildiyse goruntu kimligi
haric_lezyon = haric_hasta = None

if kaynak == "Görüntü yükle":
    dosya = st.file_uploader("Lezyon görüntüsü (JPG/PNG, en fazla 10 MB)", type=["jpg", "jpeg", "png"])
    sorgu_anahtari = None if dosya is None else dosya.file_id
else:
    secilen = st.text_input("Görüntü kimliği", placeholder="ör. ISIC_0015719").strip()
    sorgu_anahtari = f"veri:{secilen}" if secilen else None

# Sorgu goruntusu degisince ya da kaldirilinca eski sonuclari sil
if st.session_state.get("son_dosya") != sorgu_anahtari:
    st.session_state.pop("sonuclar", None)
    st.session_state.pop("sorgu_id", None)
    st.session_state["son_dosya"] = sorgu_anahtari

if kaynak == "Görüntü yükle" and dosya is not None:
    try:
        img = denetle(dosya.getvalue())         # Semiha'nin kalite denetimi; diske yazmaz
    except GoruntuHatasi as e:
        st.error(str(e))
        st.stop()
elif kaynak == "Veri setinden seç" and secilen:
    try:
        kimlik, kayit = veri_seti_kaydi(secilen)
    except FileNotFoundError:
        st.error("Üst veri dosyası bulunamadı (veri/ust_veri.parquet).")
        st.stop()
    if kayit is None:
        st.error(f"Veri setinde \"{secilen}\" kimlikli bir görüntü bulunamadı. Kimliği kontrol edin.")
        st.stop()
    # Kopya secildiyse arama asil goruntuyle yapilir; yoksa asil goruntu 1,00 benzerlikle
    # ilk sonuc olarak gelir (kopyalarin isaretlenme amaci bunu onlemek)
    secilen_kimlik, secilen_kayit = kimlik, kayit
    kimlik, kayit, gecilen = asil_goruntu(kimlik, kayit)
    if not bool(kayit["dosya_var"]) or not (VERI / kayit["dosya_yolu"]).is_file():
        st.error("Bu görüntünün dosyası bu bilgisayarda bulunamadı.")
        st.stop()
    img = str(VERI / kayit["dosya_yolu"])
    kaynak_goruntu = kimlik
    # Ayni lezyonun ve ayni hastanin diger goruntuleri sonuclara girmez; yoksa sistem
    # ayni lezyonun baska cekimini "en benzer vaka" olarak getirir.
    haric_lezyon = kayit["lezyon_id"]
    haric_hasta = kayit["hasta_id"] if pd.notna(kayit["hasta_id"]) else None
    st.caption("Aynı lezyonun ve aynı hastanın diğer görüntüleri sonuçlara dahil edilmez.")
    if gecilen:
        st.info(f"{secilen_kimlik} görüntüsü veri setinde {kimlik} görüntüsünün kopyası olarak "
                f"işaretli; arama asıl görüntüyle ({kimlik}) yapıldı.")
    elif bool(secilen_kayit["kopya_mi"]):
        st.warning("Bu görüntü veri setinde kopya olarak işaretli ama asıl görüntüsü bulunamadı; "
                   "asıl görüntü sonuçlarda çıkabilir.")

if img is not None:
    st.image(img, caption=f"Sorgu görüntüsü{' · ' + kaynak_goruntu if kaynak_goruntu else ''}",
             width=220)

    if st.button("Ara", type="primary"):
        # FR-69: yoneticinin sectigi veritabani her aramada yeniden okunur
        try:
            with uygulama_baglantisi(hekim["id"], "hekim") as baglanti:
                surum = vektor_veritabani_oku(baglanti)
        except AyarHatasi as e:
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
        t0 = time.perf_counter()
        # ileride: surum'e gore OturumluPgvectorDeposu ya da QdrantDeposu(salt_okuma=True) secilecek;
        # vektor yuklenen goruntuden modelle uretilecek, veri setinden secildiyse kayitli vektoru kullanilacak
        sonuclar = depo.ara(None, model, k, filtre)
        sure_ms = (time.perf_counter() - t0) * 1000
        st.session_state["sonuclar"] = sonuclar
        st.session_state["sure_ms"] = sure_ms
        st.session_state["surum"] = surum
        # Arama ve sonuclari kaydedilir (gecmis, geri bildirim ve paylasim bu kayda baglanir)
        try:
            st.session_state["sorgu_id"] = sorgu_kaydet(None, hekim["id"], model, filtre,
                                                        sonuclar, sure_ms, k,
                                                        kaynak_goruntu_id=kaynak_goruntu,
                                                        surum=surum)
        except (ValueError, PermissionError):
            st.session_state["sorgu_id"] = None

# --- Sonuçlar (FR-03, FR-05, FR-30, FR-31, FR-33, FR-35, NFR-08) ---
sonuclar = st.session_state.get("sonuclar")
if sonuclar is not None:
    st.warning("Bu sistem teşhis koymaz, karar destek amaçlıdır.")
    st.caption(f"Yanıt süresi: {st.session_state['sure_ms']:.0f} ms · {len(sonuclar)} sonuç · "
               f"veritabanı: {st.session_state.get('surum', 'pgvector')}")

    if not sonuclar:
        st.info("Filtrelere uyan sonuç bulunamadı. Filtreleri genişletmeyi deneyin.")
        st.stop()

    df = pd.DataFrame([asdict(s) for s in sonuclar])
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
    if sorgu_id is None:
        st.warning("Arama kaydedilemedi; geri bildirim ve paylaşım bu arama için kullanılamıyor.")
    ilgi_hatasi_goster()

    # Kartlar: benzerlik sirasi 'sira' alaninda tutulur, hekim baska bir siraya gore dizebilir (FR-30)
    kartlar = [{**asdict(s), "sira": i} for i, s in enumerate(sonuclar, start=1)]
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
        mevcut = sorgu_detayi(None, sorgu_id, hekim["id"])["geri_bildirim"]
        geri_bildirim_formu(sorgu_id, hekim["id"], mevcut)
        if st.button("Hastayla paylaş"):
            st.session_state["paylasilacak"] = {"sorgu_id": sorgu_id, "sonuc_sayisi": len(sonuclar)}
            st.switch_page("sayfalar/paylasim.py")
