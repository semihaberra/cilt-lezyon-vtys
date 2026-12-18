"""Arama ve gecmis ekranlarinin ortak parcalari: sonuc karti, ilgili vaka isareti,
geri bildirim formu, filtre ozeti."""
import io
from datetime import timedelta, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

from goruntu_isleme.sozlukler import bolge_tr, cinsiyet_tr, teshis_tr
from vt import VtHatasi, geri_bildirim_kaydet, sonuc_ilgisi_guncelle

MODEL_ADLARI = {"clip": "CLIP", "biomedclip": "BiomedCLIP", "rrf": "CLIP + BiomedCLIP (RRF)"}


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
        except (ValueError, PermissionError, VtHatasi):
            # Kaydedilemedi: kutu ekranda yanlis durumu gostermesin, onceki degerine doner
            st.session_state[anahtar] = not st.session_state[anahtar]
            st.session_state["ilgi_hatasi"] = True

    if anahtar not in st.session_state:
        st.session_state[anahtar] = bool(mevcut)
    st.checkbox("İlgili vaka", key=anahtar, on_change=kaydet)


def ilgi_hatasi_goster():
    if st.session_state.pop("ilgi_hatasi", False):
        st.error("İşaret kaydedilemedi. Lütfen tekrar deneyin.")


# --- Siralama (FR-30) ---
SIRALAMALAR = ["Benzerlik", "Yaş (küçükten büyüğe)", "Yaş (büyükten küçüğe)", "Teşhis (A–Z)",
               "Önce kötü huylular"]
_ALFABE = "abcçdefgğhıijklmnoöprsştuüvyz"


_ONCE_GELENLER = {" ": -2, "/": -1}     # kelime arasi harflerden once: "akne" < "akne vulgaris" < "akneli"


def _turkce_anahtar(metin):
    # Turkce harfleri dogru sirada dizmek icin (c, ç, d ... s, ş, t ...)
    kucuk = metin.replace("I", "ı").replace("İ", "i").lower()    # Python: "I".lower() == "i"
    return [_ONCE_GELENLER.get(h, _ALFABE.index(h) if h in _ALFABE else 100 + ord(h))
            for h in kucuk]


def yas_yok(yas):
    # Yas None ya da parquet'ten gelen NaN olabilir
    return yas is None or pd.isna(yas)


def sirala(sonuclar, secim):
    """Sonuclar (sozluk listesi) varsayilan olarak benzerlik sirasindadir; 'sira' alani bu sirayi tutar.
    Yasi bilinmeyenler yas siralamasinda her zaman sona gelir."""
    if secim == "Yaş (küçükten büyüğe)":
        return sorted(sonuclar, key=lambda s: (yas_yok(s["yas"]), 0 if yas_yok(s["yas"]) else s["yas"], s["sira"]))
    if secim == "Yaş (büyükten küçüğe)":
        return sorted(sonuclar, key=lambda s: (yas_yok(s["yas"]), 0 if yas_yok(s["yas"]) else -s["yas"], s["sira"]))
    if secim == "Teşhis (A–Z)":
        return sorted(sonuclar, key=lambda s: (_turkce_anahtar(s["teshis"]), s["sira"]))
    if secim == "Önce kötü huylular":
        return sorted(sonuclar, key=lambda s: (not s["kotu_huylu"], s["sira"]))
    return sorted(sonuclar, key=lambda s: s["sira"])


def kotu_huylu_ozeti(sonuclar):
    """FR-33: kac sonucun kotu huylu teshisli oldugunu ustte belirtir."""
    n = sum(1 for s in sonuclar if s["kotu_huylu"])
    if n:
        st.markdown(f":red[**{len(sonuclar)} sonuçtan {n} tanesi kötü huylu teşhisli.**] "
                    "Bu sonuçlar kırmızı etiketle işaretlidir.")


def _yas_metni(yas):
    return "yaş bilinmiyor" if yas_yok(yas) else f"{int(yas)} yaş"


TURKIYE = timezone(timedelta(hours=3), "TSİ")     # Turkiye 2016'dan beri yaz saati uygulamiyor


def yerel(zaman):
    """Veritabanindaki zaman (timestamptz, UTC gelir) Turkiye saatiyle gosterilir (Berra'nin notu)."""
    if zaman is None:
        return None
    if zaman.tzinfo is None:            # saat dilimi bilgisi yoksa UTC kabul edilir
        zaman = zaman.replace(tzinfo=timezone.utc)
    return zaman.astimezone(TURKIYE)


def resim_goster(yer, resim, **kwargs):
    """Sonuc goruntusunu gosterir; dosya bu bilgisayarda yoksa sayfa cokmez, not dusulur.
    (Veritabani 43.141 goruntunun yolunu tutar; dosyalarin hepsi her bilgisayarda olmayabilir.)"""
    if isinstance(resim, (str, Path)) and not Path(resim).is_file():
        yer.caption(":gray[Görüntü dosyası bu bilgisayarda bulunamadı.]")
    else:
        yer.image(resim, **kwargs)


# --- Buyuk gorunum ve sorguyla yan yana karsilastirma (FR-32, FR-34) ---
@st.dialog("Sonuç ayrıntısı", width="large")
def buyuk_gorunum(s, resim_yolu, sorgu_resmi=None):
    if sorgu_resmi is not None:
        sol, sag = st.columns(2)
        resim_goster(sol, sorgu_resmi, caption="Sorgu görüntüsü", width="stretch")
        resim_goster(sag, resim_yolu, caption=f"{s['sira']}. sonuç", width="stretch")
    else:
        resim_goster(st, resim_yolu, width="stretch")
    if s["kotu_huylu"]:
        st.error("Kötü huylu teşhisli vaka", icon=":material/warning:")
    st.markdown(
        f"**Teşhis:** {s['teshis']}  \n"
        + (f"**RRF:** {s['rrf_skoru']:.4f} (sıra: {s['sira']}) · {rrf_siralari(s)}  \n"
           if s.get("rrf_skoru") is not None else
           f"**Benzerlik:** {s['benzerlik']:.3f} (benzerlik sırası: {s['sira']})  \n")
        + f"**Yaş · cinsiyet · bölge:** {_yas_metni(s['yas'])} · {s['cinsiyet']} · {s['bolge']}  \n"
        f"**Görüntü:** {s['goruntu_id']} · **Lezyon:** {s['lezyon_id']}")
    st.caption("Bu sistem teşhis koymaz, karar destek amaçlıdır.")


def sonuc_karti(s, resim_yolu, sorgu_resmi=None, anahtar=""):
    """FR-31 sonuc karti; kotu huylular kirmizi etiketli (FR-33), 'Büyüt' ile ayrinti (FR-32, FR-34)."""
    resim_goster(st, resim_yolu)
    etiket = " :red[**▲ kötü huylu**]" if s["kotu_huylu"] else ""
    st.markdown(f"**{s['sira']}. {s['teshis']}**{etiket}")
    if s.get("rrf_skoru") is not None:
        st.caption(f"RRF: {s['rrf_skoru']:.4f}  \n{rrf_siralari(s)}")
    else:
        st.caption(f"Benzerlik: {s['benzerlik']:.2f}")
    st.write(f"{_yas_metni(s['yas'])} · {s['cinsiyet']} · {s['bolge']}")
    st.caption(s["goruntu_id"])
    if st.button("Büyüt", key=f"buyut_{anahtar}_{s['goruntu_id']}"):
        buyuk_gorunum(s, resim_yolu, sorgu_resmi)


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
        except (ValueError, PermissionError, VtHatasi):
            st.error("Geri bildirim kaydedilemedi. Lütfen tekrar deneyin.")
            return
        # Formun kayitli degerle yeniden cizilmesi icin sayfa yenilenir
        st.session_state[f"gb_kaydedildi_{sorgu_id}"] = True
        st.rerun()


# --- Sonuc listesinin disa aktarilmasi (FR-36) ---
def rrf_siralari(s):
    """RRF sonucunda her modelin sirasi ve benzerligi (o modelin ilk adaylarinda yoksa '-')."""
    def tek(ad, model):
        sira = s.get(f"{model}_sirasi")
        return f"{ad} -" if sira is None else f"{ad} #{sira} ({s[f'{model}_benzerlik']:.2f})"
    return f"{tek('CLIP', 'clip')} · {tek('BiomedCLIP', 'biomedclip')}"


def sonuc_tablosu(sonuclar):
    """Sonuc kartlarini benzerlik sirasina gore tabloya cevirir."""
    return pd.DataFrame([{
        "sıra": s["sira"], "görüntü": s["goruntu_id"], "lezyon": s["lezyon_id"],
        "teşhis": s["teshis"], "kötü huylu": "evet" if s["kotu_huylu"] else "hayır",
        "benzerlik": round(float(s["benzerlik"]), 3),
        "yaş": None if yas_yok(s["yas"]) else int(s["yas"]),
        "cinsiyet": s["cinsiyet"], "bölge": s["bolge"],
        **({"RRF skoru": round(float(s["rrf_skoru"]), 5),
            "CLIP sırası": s.get("clip_sirasi"), "BiomedCLIP sırası": s.get("biomedclip_sirasi")}
           if s.get("rrf_skoru") is not None else {}),
    } for s in sorted(sonuclar, key=lambda s: s["sira"])]).astype(
        {"yaş": "Int64"} | ({"CLIP sırası": "Int64", "BiomedCLIP sırası": "Int64"}
                            if any(s.get("rrf_skoru") is not None for s in sonuclar) else {}))


def disa_aktar(tablo, ad):
    """Raporlar ekranindakiyle ayni bicimler: Excel'de duzgun acilan CSV, JSON, XLSX.
    Dosya sunucuda saklanmaz, dogrudan tarayiciya iner."""
    st.markdown("**Sonuç listesini indir**")
    c1, c2, c3 = st.columns(3)
    c1.download_button("CSV", tablo.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                       f"{ad}.csv", "text/csv", key=f"csv_{ad}")
    c2.download_button("JSON", tablo.to_json(orient="records", force_ascii=False, indent=2).encode("utf-8"),
                       f"{ad}.json", "application/json", key=f"json_{ad}")
    try:
        tampon = io.BytesIO()
        tablo.to_excel(tampon, index=False, sheet_name="sonuclar")
        c3.download_button("Excel (XLSX)", tampon.getvalue(), f"{ad}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           key=f"xlsx_{ad}")
    except ImportError:
        c3.caption("Excel için openpyxl kurulu değil: pip install openpyxl")
