"""Yonetici ekrani: veri seti ozeti (FR-56), kullanici yonetimi (FR-14, FR-19),
model karsilastirma (FR-46, FR-47) ve veritabani kiyaslama sonuclari (FR-71)."""
from pathlib import Path

import bcrypt
import pandas as pd
import streamlit as st

from kimlik import rol_gerekli
from sahte_oturum import uygulama_baglantisi
from sahte_kullanici import (KullaniciHatasi, kullanici_olustur, kullanici_durum_degistir,
                             kullanicilari_listele)

rol_gerekli("yonetici")
yonetici = st.session_state["kullanici"]

KOK = Path(__file__).resolve().parents[2]
VERI = KOK / "veri"
SONUCLAR = KOK / "kiyaslama" / "sonuclar"
VERI_SETLERI = {"isic2020": "ISIC 2020", "ham10000": "HAM10000"}
ROLLER = {"hekim": "Hekim", "hasta": "Hasta", "yonetici": "Yönetici"}
EN_AZ_SIFRE = 8

st.title("Yönetim")
ozet_sekme, kullanici_sekme, model_sekme, vt_sekme = st.tabs(
    ["Veri seti özeti", "Kullanıcılar", "Model karşılaştırma", "Veritabanı kıyaslama"])


# ---------------------------------------------------------------- Veri seti ozeti (FR-56)
@st.cache_data
def ust_veri():
    return pd.read_parquet(VERI / "ust_veri.parquet",
                           columns=["goruntu_id", "lezyon_id", "hasta_id", "veri_seti",
                                    "teshis", "teshis_kod", "kopya_mi"])


with ozet_sekme:
    try:
        df = ust_veri()
    except FileNotFoundError:
        st.error("Üst veri dosyası bulunamadı (veri/ust_veri.parquet). Veriyi indirip veri klasörüne koyun.")
    else:
        kopya = df["kopya_mi"].fillna(False).astype(bool)
        aranabilir = df[~kopya]
        s1, s2, s3, s4, s5 = st.columns(5)
        s1.metric("Toplam görüntü", f"{len(df):,}".replace(",", "."))
        s2.metric("Aranabilir görüntü", f"{len(aranabilir):,}".replace(",", "."),
                  help="Kopya olarak işaretlenen görüntüler aramaya ve raporlara girmez.")
        s3.metric("Kopya görüntü", f"{int(kopya.sum()):,}".replace(",", "."))
        s4.metric("Lezyon", f"{df['lezyon_id'].nunique():,}".replace(",", "."))
        s5.metric("Hasta", f"{df['hasta_id'].nunique():,}".replace(",", "."),
                  help="Yalnızca ISIC 2020'de hasta kimliği var; HAM10000 görüntüleri sayılmaz.")

        st.subheader("Veri setine göre")
        tablo = (df.assign(kopya=kopya)
                   .groupby("veri_seti")
                   .agg(görüntü=("goruntu_id", "size"), kopya=("kopya", "sum"),
                        lezyon=("lezyon_id", "nunique"), hasta=("hasta_id", "nunique")))
        tablo.index = [VERI_SETLERI.get(v, v) for v in tablo.index]
        tablo["aranabilir"] = tablo["görüntü"] - tablo["kopya"]
        st.dataframe(tablo[["görüntü", "aranabilir", "kopya", "lezyon", "hasta"]], width="stretch")

        st.subheader("Teşhise göre (aranabilir görüntüler)")
        teshis = (aranabilir.groupby("teshis").size().sort_values(ascending=False)
                  .rename("görüntü").to_frame())
        teshis["oran (%)"] = (100 * teshis["görüntü"] / teshis["görüntü"].sum()).round(1)
        bilinen = aranabilir[aranabilir["teshis_kod"] != "unknown"]["teshis_kod"].nunique()
        st.caption(f"{bilinen} farklı teşhis sınıfı (bilinmeyenler hariç).")
        st.dataframe(teshis, width="stretch")


# ---------------------------------------------------------------- Kullanicilar (FR-14, FR-19)
with kullanici_sekme:
    if st.session_state.pop("kullanici_mesaji", None) is not None:
        st.success(st.session_state.pop("kullanici_mesaj_metni"))

    try:
        with uygulama_baglantisi(yonetici["id"], "yonetici") as baglanti:
            kullanicilar = kullanicilari_listele(baglanti)
    except KullaniciHatasi as e:
        st.error(str(e))
        st.stop()

    st.subheader("Hesaplar")
    st.dataframe(pd.DataFrame([{
        "Ad soyad": k["ad_soyad"],
        "E-posta": k["eposta"],
        "Rol": ROLLER.get(k["rol"], k["rol"]),
        "Durum": "aktif" if k["aktif_mi"] else "pasif",
        "Oluşturulma": k["olusturma_zamani"].strftime("%d.%m.%Y %H:%M") if k["olusturma_zamani"] else "",
    } for k in kullanicilar]), hide_index=True, width="stretch")

    sol, sag = st.columns(2)

    with sol:
        st.subheader("Yeni hesap aç")
        with st.form("yeni_hesap", clear_on_submit=False):
            ad = st.text_input("Ad soyad")
            eposta = st.text_input("E-posta")
            rol = st.radio("Rol", ["hekim", "yonetici"], format_func=ROLLER.get, horizontal=True)
            sifre = st.text_input("Geçici şifre", type="password",
                                  help=f"En az {EN_AZ_SIFRE} karakter. Kullanıcıya güvenli bir yoldan iletin.")
            sifre2 = st.text_input("Geçici şifre (tekrar)", type="password")
            ac = st.form_submit_button("Hesabı aç", type="primary")
        if ac:
            if len(sifre) < EN_AZ_SIFRE:
                st.error(f"Şifre en az {EN_AZ_SIFRE} karakter olmalı.")
            elif sifre != sifre2:
                st.error("Şifreler aynı değil.")
            else:
                # Sifre uygulamada bcrypt ile ozetlenir; veritabanina yalnizca ozet gider (NFR-06)
                ozet = bcrypt.hashpw(sifre.encode(), bcrypt.gensalt()).decode()
                try:
                    with uygulama_baglantisi(yonetici["id"], "yonetici") as baglanti:
                        kullanici_olustur(baglanti, ad, eposta, ozet, rol)
                except KullaniciHatasi as e:
                    st.error(str(e))
                else:
                    st.session_state["kullanici_mesaji"] = True
                    st.session_state["kullanici_mesaj_metni"] = (
                        f"{ROLLER[rol]} hesabı açıldı: {eposta.strip().lower()}")
                    st.rerun()

    with sag:
        st.subheader("Hekim hesabını pasif / aktif yap")
        hekimler = [k for k in kullanicilar if k["rol"] == "hekim"]
        if not hekimler:
            st.info("Kayıtlı hekim hesabı yok.")
        else:
            secili = st.selectbox(
                "Hekim", hekimler,
                format_func=lambda k: f"{k['ad_soyad']} ({k['eposta']}) · "
                                      f"{'aktif' if k['aktif_mi'] else 'pasif'}")
            yeni_durum = not secili["aktif_mi"]
            etiket = "Aktif yap" if yeni_durum else "Pasif yap"
            st.caption("Pasif hesap giriş yapamaz ve paylaşım alamaz. Şimdilik yalnızca "
                       "hekim hesapları pasif yapılabilir (FR-19).")
            if st.button(etiket):
                try:
                    with uygulama_baglantisi(yonetici["id"], "yonetici") as baglanti:
                        kullanici_durum_degistir(baglanti, secili["kullanici_id"], yeni_durum)
                except KullaniciHatasi as e:
                    st.error(str(e))
                else:
                    st.session_state["kullanici_mesaji"] = True
                    st.session_state["kullanici_mesaj_metni"] = (
                        f"{secili['ad_soyad']} hesabı {'aktif' if yeni_durum else 'pasif'} yapıldı.")
                    st.rerun()


# ---------------------------------------------------------------- Model karsilastirma (FR-46, FR-47)
with model_sekme:
    yol = SONUCLAR / "model_karsilastirma.csv"
    if not yol.is_file():
        st.info("Model karşılaştırma sonucu bulunamadı (kiyaslama/sonuclar/model_karsilastirma.csv).")
    else:
        mk = pd.read_csv(yol, sep=";")
        genel = mk[mk["teshis"].str.startswith("Genel")].iloc[0]
        siniflar = mk[~mk["teshis"].str.startswith("Genel")]

        st.markdown("Her teşhisten en fazla 50 sorgu görüntüsü için iki modelde en benzer 10 vaka "
                    "bulundu (aynı lezyon ve aynı hasta hariç; yalnızca teşhisi bilinen, kopya "
                    "olmayan görüntüler). Ölçüt: sonuçlardan kaçının sorguyla aynı teşhise sahip olduğu.")
        def yuzde(x):
            return f"%{x:.1f}".replace(".", ",")

        def puan(x):
            return f"{x:+.1f} puan".replace(".", ",")

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("CLIP · ilk 10", yuzde(genel["clip_ilk10"]))
        m2.metric("BiomedCLIP · ilk 10", yuzde(genel["biomedclip_ilk10"]),
                  delta=puan(genel["fark_ilk10"]))
        m3.metric("CLIP · ilk sonuç", yuzde(genel["clip_ilk1"]))
        m4.metric("BiomedCLIP · ilk sonuç", yuzde(genel["biomedclip_ilk1"]),
                  delta=puan(genel["biomedclip_ilk1"] - genel["clip_ilk1"]))
        st.caption(f"{int(genel['sorgu_sayisi'])} sorgu · şans düzeyi ortalaması {yuzde(genel['sans_duzeyi'])}")

        st.subheader("Teşhis sınıfına göre ilk 10 sonuçta doğru teşhis oranı (%)")
        yeterli = siniflar[siniflar["sorgu_sayisi"] >= 5]
        grafik = yeterli.set_index("teshis")[["clip_ilk10", "biomedclip_ilk10", "sans_duzeyi"]]
        grafik.columns = ["CLIP", "BiomedCLIP", "Şans düzeyi"]
        st.bar_chart(grafik, horizontal=True, stack=False)

        st.dataframe(siniflar.rename(columns={
            "teshis": "Teşhis", "sorgu_sayisi": "Sorgu", "sans_duzeyi": "Şans düzeyi",
            "clip_ilk1": "CLIP ilk 1", "biomedclip_ilk1": "BiomedCLIP ilk 1",
            "clip_ilk5": "CLIP ilk 5", "biomedclip_ilk5": "BiomedCLIP ilk 5",
            "clip_ilk10": "CLIP ilk 10", "biomedclip_ilk10": "BiomedCLIP ilk 10",
            "fark_ilk10": "Fark (ilk 10)"}), hide_index=True, width="stretch")

        with st.expander("Sonuçları yorumlarken"):
            st.markdown(
                "- Her teşhisten eşit sayıda (en fazla 50) sorgu alındığı için **Genel** satırı gerçek "
                "veri dağılımını değil, sınıfların ortalamasını yansıtır.\n"
                "- **Şans düzeyi:** rastgele 10 vaka seçilseydi beklenen doğru oran. Nevüs verinin "
                "çoğunluğu olduğu için şans düzeyi yüksektir.\n"
                "- Sorgu sayısı 5'ten az olan sınıflar grafikte gösterilmez. Atipik melanositik "
                "proliferasyon, sütlü kahve lekesi ve solar lentigoda %0 çıkması modelin hatası "
                "değildir: aynı lezyon ve aynı hasta dışarıda tutulunca bulunabilecek başka vaka kalmaz.\n"
                "- Sınıf başına en fazla 50 sorgu olduğu için birkaç puanlık sınıf farkları kesin "
                "değildir; büyük farklar (ör. vasküler lezyon) daha güvenilirdir.")


# ---------------------------------------------------------------- Veritabani kiyaslama (FR-71)
with vt_sekme:
    dosyalar = sorted(SONUCLAR.glob("ozet_*.csv")) if SONUCLAR.is_dir() else []
    if not dosyalar:
        st.info("pgvector ve Qdrant kıyaslama sonuçları burada gösterilecek. Sonuç dosyaları "
                "(kiyaslama/sonuclar/ozet_*.csv) Şevval'in dalı birleşince eklenecek.")
    for dosya in dosyalar:
        st.subheader(dosya.stem.removeprefix("ozet_").replace("_", " "))
        try:
            st.dataframe(pd.read_csv(dosya, sep=None, engine="python"), hide_index=True, width="stretch")
        except (pd.errors.ParserError, UnicodeDecodeError):
            st.warning(f"{dosya.name} okunamadı.")
