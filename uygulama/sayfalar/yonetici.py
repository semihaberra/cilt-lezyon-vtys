"""Yonetici ekrani: veri seti ozeti (FR-56), kullanici yonetimi (FR-14, FR-19),
model karsilastirma (FR-46, FR-47), veritabani kiyaslama sonuclari (FR-71) ve
aramalarda kullanilacak vektor veritabaninin secimi (FR-69)."""
from pathlib import Path

import pandas as pd
import streamlit as st

from kimlik import rol_gerekli
from bilesenler import yerel
from vt import (AyarHatasi, VtHatasi, qdrant_hazir_mi, uygulama_baglantisi,
                vektor_veritabani_degistir, vektor_veritabani_oku, veri_seti_ozeti)
from sifre_kontrol import EN_AZ_SIFRE, SifreHatasi, sifre_kural_hatasi, sifre_ozetle
from vt import KullaniciHatasi, kullanici_olustur, kullanici_durum_degistir, kullanicilari_listele

rol_gerekli("yonetici")
yonetici = st.session_state["kullanici"]

KOK = Path(__file__).resolve().parents[2]
SONUCLAR = KOK / "kiyaslama" / "sonuclar"
VERI_SETLERI = {"isic2020": "ISIC 2020", "ham10000": "HAM10000"}
ROLLER = {"hekim": "Hekim", "hasta": "Hasta", "yonetici": "Yönetici"}
SURUM_ADLARI = {"pgvector": "PostgreSQL + pgvector", "qdrant": "Qdrant"}

st.title("Yönetim")
ozet_sekme, kullanici_sekme, model_sekme, vt_sekme, ayar_sekme = st.tabs(
    ["Veri seti özeti", "Kullanıcılar", "Model karşılaştırma", "Veritabanı kıyaslama",
     "Arama veritabanı"])


# ---------------------------------------------------------------- Veri seti ozeti (FR-56)
# Nehir #17-3: ozet veritabanindaki guncel kayitlardan hesaplanir (parquet'ten degil)
with ozet_sekme:
    if st.button("Özeti yenile", help="Özet 10 dakika önbellekte tutulur; yeni kayıt eklendiyse "
                                       "hemen güncellemek için kullanın."):
        veri_seti_ozeti.clear()
    try:
        df = veri_seti_ozeti(yonetici["id"])
    except VtHatasi as e:
        st.error(str(e))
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
def kullanici_bolumu(kullanicilar):
    st.subheader("Hesaplar")
    st.dataframe(pd.DataFrame([{
        "Ad soyad": k["ad_soyad"],
        "E-posta": k["eposta"],
        "Rol": ROLLER.get(k["rol"], k["rol"]),
        "Durum": "aktif" if k["aktif_mi"] else "pasif",
        "Oluşturulma": yerel(k["olusturma_zamani"]).strftime("%d.%m.%Y %H:%M") if k["olusturma_zamani"] else "",
    } for k in kullanicilar]), hide_index=True, width="stretch")

    sol, sag = st.columns(2)

    with sol:
        st.subheader("Yeni hesap aç")
        # Basarili kayittan sonra form numarasi artar, alanlar (sifre dahil) bos gelir
        form_no = st.session_state.setdefault("yeni_hesap_no", 0)
        with st.form(f"yeni_hesap_{form_no}", clear_on_submit=False):
            ad = st.text_input("Ad soyad")
            eposta = st.text_input("E-posta")
            rol = st.radio("Rol", ["hekim", "yonetici"], format_func=ROLLER.get, horizontal=True)
            sifre = st.text_input("Geçici şifre", type="password",
                                  help=f"En az {EN_AZ_SIFRE} karakter, en fazla 72 bayt. Kullanıcıya güvenli bir yoldan iletin.")
            sifre2 = st.text_input("Geçici şifre (tekrar)", type="password")
            ac = st.form_submit_button("Hesabı aç", type="primary")
        if ac:
            if hata := sifre_kural_hatasi(sifre):
                st.error(hata)
            elif sifre != sifre2:
                st.error("Şifreler aynı değil.")
            else:
                # Sifre uygulamada bcrypt ile ozetlenir; veritabanina yalnizca ozet gider (NFR-06)
                try:
                    ozet = sifre_ozetle(sifre)
                    with uygulama_baglantisi(yonetici["id"], "yonetici") as baglanti:
                        kullanici_olustur(baglanti, ad, eposta, ozet, rol)
                except (SifreHatasi, KullaniciHatasi) as e:
                    st.error(str(e))
                else:
                    st.session_state["kullanici_mesaji"] = True
                    st.session_state["kullanici_mesaj_metni"] = (
                        f"{ROLLER[rol]} hesabı açıldı: {eposta.strip().lower()}")
                    st.session_state["yeni_hesap_no"] = form_no + 1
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


with kullanici_sekme:
    if st.session_state.pop("kullanici_mesaji", None) is not None:
        st.success(st.session_state.pop("kullanici_mesaj_metni"))
    try:
        with uygulama_baglantisi(yonetici["id"], "yonetici") as baglanti:
            kullanicilar = kullanicilari_listele(baglanti)
    except KullaniciHatasi as e:
        st.error(str(e))    # st.stop() kullanilmaz: diger sekmeleri de durdururdu
    else:
        kullanici_bolumu(kullanicilar)


# ---------------------------------------------------------------- Model karsilastirma (FR-46, FR-47)
with model_sekme:
    yol = SONUCLAR / "model_karsilastirma.csv"
    if not yol.is_file():
        st.info("Model karşılaştırma sonucu bulunamadı (kiyaslama/sonuclar/model_karsilastirma.csv).")
    else:
        GEREKLI = {"teshis", "sorgu_sayisi", "clip_ilk10", "biomedclip_ilk10", "fark_ilk10",
                   "clip_ilk1", "biomedclip_ilk1", "sans_duzeyi"}
        try:
            mk = pd.read_csv(yol, sep=";", encoding="utf-8-sig")
            eksik = GEREKLI - set(mk.columns)
            if eksik:
                raise ValueError("eksik sütun: " + ", ".join(sorted(eksik)))
            sayisal = sorted(GEREKLI - {"teshis"})
            mk[sayisal] = mk[sayisal].apply(pd.to_numeric, errors="raise")
            genel_satir = mk[mk["teshis"].astype(str).str.startswith("Genel")]
            if genel_satir.empty:
                raise ValueError("Genel satırı yok")
        except (ValueError, TypeError, pd.errors.ParserError, UnicodeDecodeError) as e:
            st.error(f"model_karsilastirma.csv okunamadı ya da biçimi beklenenden farklı ({e}).")
            st.stop()
        genel = genel_satir.iloc[0]
        siniflar = mk[~mk["teshis"].astype(str).str.startswith("Genel")]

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
        st.caption(f"Genel: seçilen {int(genel['sorgu_sayisi'])} sorgunun ortalaması · "
                   f"şans düzeyi yaklaşık {yuzde(genel['sans_duzeyi'])}")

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
                "- **Genel** satırı seçilen bütün sorguların ortalamasıdır; sınıfların eşit ağırlıklı "
                "ortalaması değildir. Her teşhisten en fazla 50 sorgu alındığı için az görüntülü "
                "sınıflar, gerçek veri dağılımındaki paylarından daha fazla temsil edilir.\n"
                "- **Şans düzeyi** yaklaşık bir referanstır: rastgele 10 vaka seçilseydi beklenecek "
                "doğru oran. Nevüs verinin çoğunluğu olduğu için şans düzeyi yüksektir.\n"
                "- Sorgu sayısı 5'ten az olan sınıflar grafikte gösterilmez. Atipik melanositik "
                "proliferasyon, sütlü kahve lekesi ve solar lentigoda %0 çıkması modelin hatası "
                "değildir: aynı lezyon ve aynı hasta dışarıda tutulunca bulunabilecek başka vaka kalmaz.\n"
                "- Sınıf başına en fazla 50 sorgu olduğu için birkaç puanlık sınıf farkları kesin "
                "değildir; büyük farklar (ör. vasküler lezyon) daha güvenilirdir.")


# ---------------------------------------------------------------- Veritabani kiyaslama (FR-71)
def csv_goster(dosya):
    try:
        st.dataframe(pd.read_csv(dosya, sep=None, engine="python"), hide_index=True, width="stretch")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError):
        st.warning(f"{dosya.name} okunamadı.")


with vt_sekme:
    var = SONUCLAR.is_dir()
    # Nihai sonuclar: gercek veriden ayrilan holdout sorgulariyla (ozet_*holdout*.csv)
    nihai = sorted(SONUCLAR.glob("ozet_*holdout*.csv")) if var else []
    # On deneyler: gercek vektorler gelmeden once yapay/rastgele veriyle yapilan olcumler
    on_deney = sorted(d for d in SONUCLAR.glob("kiyaslama_*.csv")
                      if "holdout" not in d.name) if var else []
    if not nihai and not on_deney:
        st.info("pgvector ve Qdrant kıyaslama sonuçları bulunamadı (kiyaslama/sonuclar/).")
    if nihai:
        st.subheader("Nihai kıyaslama (gerçek veri, holdout sorguları)")
        st.caption("Ölçümler tek makinede yapıldı; yük Python'dan üretildi, Qdrant'a REST "
                   "üzerinden bağlanıldı. Değerler bu ortam için alt sınırdır, genel bir performans "
                   "iddiası değildir.")
        for dosya in nihai:
            st.markdown(f"**{dosya.stem.removeprefix('ozet_').replace('_', ' ')}**")
            csv_goster(dosya)
    if on_deney:
        with st.expander("Ön deneyler (gerçek vektörlerden önce, yapay veriyle)"):
            st.caption("Bu ölçümler yöntemi denemek içindir; nihai karşılaştırma yukarıdadır.")
            for dosya in on_deney:
                st.markdown(f"**{dosya.stem.removeprefix('kiyaslama_').replace('_', ' ')}**")
                csv_goster(dosya)


# ---------------------------------------------------------------- Arama veritabani (FR-69)
with ayar_sekme:
    st.subheader("Aramalarda kullanılacak vektör veritabanı")
    st.markdown("Seçim bütün hekimler için geçerlidir ve bir sonraki aramadan itibaren uygulanır. "
                "Her arama hangi veritabanında yapıldıysa o bilgiyle kaydedilir. İki veritabanı "
                "aynı vektörleri tutar; hız ve kaynak kullanımı farkı için "
                "\"Veritabanı kıyaslama\" sekmesine bakın.")
    if (mesaj := st.session_state.pop("ayar_mesaji", None)) is not None:
        st.success(mesaj)
    try:
        with uygulama_baglantisi(yonetici["id"], "yonetici") as baglanti:
            mevcut = vektor_veritabani_oku(baglanti)
    except AyarHatasi as e:
        st.error(str(e))
    else:
        st.caption(f"Şu an kullanılan: **{SURUM_ADLARI[mevcut]}**")
        secim = st.radio("Veritabanı", list(SURUM_ADLARI), index=list(SURUM_ADLARI).index(mevcut),
                         format_func=SURUM_ADLARI.get, horizontal=True, key="ayar_surum")
        if st.button("Kaydet", disabled=secim == mevcut, key="ayar_kaydet"):
            if secim == "qdrant":
                hazir, bilgi = qdrant_hazir_mi()
                if not hazir:
                    st.error(f"Qdrant seçilemedi: {bilgi} Aramalar {SURUM_ADLARI[mevcut]} ile "
                             "yapılmaya devam ediyor.")
                    st.stop()
            try:
                with uygulama_baglantisi(yonetici["id"], "yonetici") as baglanti:
                    vektor_veritabani_degistir(baglanti, secim)
            except AyarHatasi as e:
                st.error(str(e))
            else:
                st.session_state["ayar_mesaji"] = (f"Aramalar artık {SURUM_ADLARI[secim]} "
                                                   "ile yapılacak.")
                st.rerun()
