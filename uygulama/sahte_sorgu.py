"""Gecici sorgu kayit katmani: Nehir'in veritabani/sorgu_kayit.py ve
veritabani/sorgu_gecmisi.py dosyalarindaki fonksiyonlari taklit eder
(ayni adlar, ayni parametreler, ayni donus bicimleri).
Ilk parametre (baglanti) gercekte uygulama_baglantisi(kullanici_id, rol) ile
acilan baglantidir; burada kullanilmaz, ekranlar None gonderir.
Veritabani baglaninca ekranlardaki import satiri degisecek, ekranlar ayni kalacak."""
import itertools
import math
from dataclasses import asdict, fields
import time
from datetime import datetime

import streamlit as st


@st.cache_resource
def _depo():
    # Sunucu acik kaldikca butun oturumlar ayni kayitlari gorur.
    return {"sorgular": {}, "geri_bildirimler": {}, "sayac": itertools.count(1),
            "gb_sayac": itertools.count(1)}


def _sorgu_kontrol(sorgu_id, hekim_id):
    s = _depo()["sorgular"].get(sorgu_id)
    if s is None or s["sorgu"]["hekim_id"] != hekim_id:
        raise PermissionError("Sorgu bulunamadi veya erisim yetkisi yok.")
    return s


def sorgu_sahibi(sorgu_id):
    """Paylasim katmani icin: sorguyu yapan hekimin kimligi (yoksa None)."""
    s = _depo()["sorgular"].get(sorgu_id)
    return None if s is None else s["sorgu"]["hekim_id"]


# --- sorgu_kayit.py karsiliklari ---

def sorgu_kaydet(baglanti, hekim_id, model, filtre, sonuclar, yanit_suresi_ms, k,
                 sorgu_vektoru=None, kaynak_goruntu_id=None, surum="pgvector", gruplu=False):
    if not model or not model.strip():
        raise ValueError("Model adi bos olamaz.")
    if k <= 0:
        raise ValueError("Sonuc sayisi pozitif olmali.")
    if not math.isfinite(yanit_suresi_ms) or yanit_suresi_ms < 0:
        raise ValueError("Gecersiz yanit suresi.")
    sonuclar = list(sonuclar)
    if len(sonuclar) > k:
        raise ValueError("Sonuc sayisi siniri asildi.")
    for s in sonuclar:
        if not 0 <= float(s.benzerlik) <= 1:
            raise ValueError("Gecersiz benzerlik skoru.")

    filtreler = asdict(filtre)
    filtreler.update(model=model, k=k, surum=surum, gruplu=gruplu)
    d = _depo()
    sorgu_id = next(d["sayac"])
    d["sorgular"][sorgu_id] = {
        "sorgu": {
            "sorgu_id": sorgu_id, "hekim_id": hekim_id, "zaman": datetime.now(),
            "sorgu_kaynagi": "veri seti" if kaynak_goruntu_id is not None else "yüklenen",
            "kaynak_goruntu_id": kaynak_goruntu_id, "filtreler": filtreler,
            "sonuc_sayisi": len(sonuclar), "yanit_suresi_ms": round(yanit_suresi_ms, 3),
        },
        # sorgu_detayi'nin dondurdugu sonuc satirlari
        "sonuclar": [
            {"goruntu_id": s.goruntu_id, "sira": i, "benzerlik": float(s.benzerlik),
             "ilgili_mi": None, "lezyon_id": s.lezyon_id, "teshis": s.teshis,
             "kotu_huylu": s.kotu_huylu, "yas": s.yas, "cinsiyet": s.cinsiyet,
             "bolge": s.bolge, "dosya_yolu": s.dosya_yolu}
            for i, s in enumerate(sonuclar, start=1)
        ],
    }
    return sorgu_id


def geri_bildirim_kaydet(baglanti, sorgu_id, hekim_id, faydali_mi, yorum=None):
    """Sorgu basina tek geri bildirim; ikinci kez gonderilirse guncellenir (ON CONFLICT)."""
    if not isinstance(faydali_mi, bool):
        raise ValueError("Faydali bilgisi boolean olmali.")
    _sorgu_kontrol(sorgu_id, hekim_id)
    d = _depo()
    eski = d["geri_bildirimler"].get(sorgu_id)
    gb_id = eski["geribildirim_id"] if eski else next(d["gb_sayac"])
    d["geri_bildirimler"][sorgu_id] = {"geribildirim_id": gb_id, "faydali_mi": faydali_mi,
                                       "yorum": yorum, "zaman": datetime.now()}
    return gb_id


def sonuc_ilgisi_guncelle(baglanti, sorgu_id, hekim_id, goruntu_id, ilgili_mi):
    if not isinstance(ilgili_mi, bool):
        raise ValueError("Ilgili bilgisi boolean olmali.")
    s = _sorgu_kontrol(sorgu_id, hekim_id)
    for satir in s["sonuclar"]:
        if satir["goruntu_id"] == goruntu_id:
            satir["ilgili_mi"] = ilgili_mi
            return
    raise ValueError("Sorgu sonucu bulunamadi.")


# --- sorgu_gecmisi.py karsiliklari ---

def gecmis_sorgular(baglanti, hekim_id, limit=100, offset=0):
    if not 1 <= limit <= 1000:
        raise ValueError("Gecersiz sorgu limiti.")
    if offset < 0:
        raise ValueError("Gecersiz offset.")
    kayitlar = [dict(s["sorgu"]) for s in _depo()["sorgular"].values()
                if s["sorgu"]["hekim_id"] == hekim_id]
    kayitlar.sort(key=lambda r: (r["zaman"], r["sorgu_id"]), reverse=True)
    for r in kayitlar:
        r.pop("hekim_id")
    return kayitlar[offset:offset + limit]


def sorgu_detayi(baglanti, sorgu_id, hekim_id):
    s = _sorgu_kontrol(sorgu_id, hekim_id)
    gb = _depo()["geri_bildirimler"].get(sorgu_id)
    return {"sorgu": dict(s["sorgu"]),
            "sonuclar": [dict(r) for r in s["sonuclar"]],
            "geri_bildirim": dict(gb) if gb else None}


def yeniden_ara(baglanti, sorgu_id, hekim_id, depolar, qdrant_vektor_oku=None):
    """sorgu_gecmisi.yeniden_ara karsiligi: eski sorgunun kayitli modeli, k'si, filtreleri ve
    VERITABANI SURUMUYLE (o anki ayarla degil) aramayi yeniden calistirir. Yeni sonuclari
    kaydetmez; kaydi ekran sorgu_kaydet ile yapar. Gercekte kayitli sorgu vektoru kullanilir."""
    s = _sorgu_kontrol(sorgu_id, hekim_id)
    f = s["sorgu"]["filtreler"]
    for alan in ("model", "k", "surum", "gruplu"):
        if alan not in f:
            raise ValueError("Sorgunun kayitli bilgisi eksik.")
    depo = depolar.get(f["surum"])
    if depo is None:
        raise ValueError("Gerekli vaka deposu bulunamadi.")
    from sahte_depo import Filtre
    alanlar = {a.name for a in fields(Filtre)}
    filtre = Filtre(**{ad: deger for ad, deger in f.items() if ad in alanlar})
    t0 = time.perf_counter()
    sonuclar = depo.ara(None, f["model"], f["k"], filtre)
    return {"eski_sorgu_id": sorgu_id, "hekim_id": hekim_id, "model": f["model"], "k": f["k"],
            "surum": f["surum"], "gruplu": f["gruplu"], "filtre": filtre, "vektor": None,
            "kaynak_goruntu_id": s["sorgu"]["kaynak_goruntu_id"], "sonuclar": sonuclar,
            "yanit_suresi_ms": (time.perf_counter() - t0) * 1000}
