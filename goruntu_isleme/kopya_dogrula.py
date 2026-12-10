"""Şevval'in Qdrant taramasında bulduğu şüpheli kopya çiftlerini
piksel düzeyinde doğrular.

Kullanım (proje kök klasöründen):
    python goruntu_isleme/kopya_dogrula.py
"""
import hashlib
from pathlib import Path

import numpy as np
from PIL import Image

VERI = Path("veri")
CIKTI = VERI / "kopya_kontrol"
UZANTILAR = {".jpg", ".jpeg", ".png"}
AYNI_ESIK = 3.0  # 0-255 ölçeğinde ortalama piksel farkı

AYNI_LEZYON = [
    ("ISIC_2074396", "ISIC_8689583"),
    ("ISIC_6063252", "ISIC_7195645"),
    ("ISIC_7607101", "ISIC_7675261"),
    ("ISIC_0024366", "ISIC_0029861"),
    ("ISIC_6450285", "ISIC_6548307"),
    ("ISIC_2718135", "ISIC_9409255"),
    ("ISIC_5492174", "ISIC_6705662"),
    ("ISIC_6284722", "ISIC_8262759"),
    ("ISIC_1642492", "ISIC_8776686"),
    ("ISIC_0024777", "ISIC_0029938"),
]

FARKLI_LEZYON = [
    ("ISIC_2887033", "ISIC_5194874"),
    ("ISIC_1746875", "ISIC_2687641"),
    ("ISIC_3385071", "ISIC_9956374"),
]


def dosya_dizini():
    """veri/ altındaki tüm ISIC görüntülerini {kimlik: yol} olarak toplar."""
    dizin = {}
    for yol in VERI.rglob("*"):
        if yol.suffix.lower() in UZANTILAR and yol.stem.startswith("ISIC_"):
            dizin.setdefault(yol.stem, yol)
    return dizin


def md5(yol):
    return hashlib.md5(yol.read_bytes()).hexdigest()


def kucuk_gri(yol, boyut=256):
    with Image.open(yol) as g:
        g = g.convert("L").resize((boyut, boyut), Image.BILINEAR)
        return np.asarray(g, dtype=np.float32)


def boyutlar(yol):
    with Image.open(yol) as g:
        return g.size


def yan_yana_kaydet(yol1, yol2, hedef):
    with Image.open(yol1) as g1, Image.open(yol2) as g2:
        a = g1.convert("RGB")
        b = g2.convert("RGB")
    a.thumbnail((400, 400))
    b.thumbnail((400, 400))
    tuval = Image.new("RGB", (a.width + b.width + 10, max(a.height, b.height)), "white")
    tuval.paste(a, (0, 0))
    tuval.paste(b, (a.width + 10, 0))
    tuval.save(hedef)


def karsilastir(grup_adi, ciftler, dizin):
    print(f"\n=== {grup_adi} ===")
    for k1, k2 in ciftler:
        y1, y2 = dizin.get(k1), dizin.get(k2)
        if y1 is None or y2 is None:
            eksik = k1 if y1 is None else k2
            print(f"{k1} / {k2}: DOSYA BULUNAMADI ({eksik})")
            continue

        ayni_dosya = md5(y1) == md5(y2)
        fark = float(np.abs(kucuk_gri(y1) - kucuk_gri(y2)).mean())

        if ayni_dosya:
            karar = "BİREBİR AYNI DOSYA"
        elif fark < AYNI_ESIK:
            karar = "AYNI GÖRÜNTÜ (boyut/sıkıştırma farklı)"
        else:
            karar = "FARKLI OLABİLİR - gözle bak"

        print(f"{k1} {boyutlar(y1)} / {k2} {boyutlar(y2)} | "
              f"piksel farkı: {fark:6.2f} | {karar}")
        yan_yana_kaydet(y1, y2, CIKTI / f"{k1}__{k2}.png")


def main():
    CIKTI.mkdir(parents=True, exist_ok=True)
    print("Görüntüler taranıyor...")
    dizin = dosya_dizini()
    print(f"{len(dizin)} görüntü bulundu.")
    karsilastir("Aynı lezyon", AYNI_LEZYON, dizin)
    karsilastir("Farklı lezyon", FARKLI_LEZYON, dizin)
    print(f"\nYan yana görüntüler: {CIKTI}")


if __name__ == "__main__":
    main()