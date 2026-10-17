"""Yüklenen görüntünün kalite denetimi (FR-20, FR-23).

Bulanıklık eşiği 03_bulaniklik_esigi.ipynb not defterinde veriden belirlendi.
"""
import io

import cv2
import numpy as np
from PIL import Image, ImageOps

EN_BUYUK_BAYT = 10 * 1024 * 1024   # 10 MB
EN_KUCUK_KENAR = 224               # piksel; modellerin giriş boyutu
OLCUM_KENARI = 512                 # kısa kenar bundan büyükse ölçümden önce bu boyuta küçültülür (büyütülmez)
BULANIKLIK_ESIGI = 3.0             # gerçek görüntülerde en düşük ~4,9; belirgin bulanıklıkta en yüksek ~2,2


class GoruntuHatasi(Exception):
    """Kullanıcıya gösterilecek, çözüm öneren hata mesajı."""


def laplace_varyansi(gri: np.ndarray, hedef: int = OLCUM_KENARI) -> float:
    """Kısa kenar hedeften büyükse görüntüyü küçültür (asla büyütmez), Laplace varyansını döndürür."""
    olcek = min(1.0, hedef / min(gri.shape))
    if olcek < 1.0:
        gri = cv2.resize(gri, None, fx=olcek, fy=olcek, interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(gri, cv2.CV_64F).var())


def denetle(veri: bytes) -> Image.Image:
    """Yüklenen dosyayı denetler; sorun yoksa RGB görüntü döndürür, varsa GoruntuHatasi fırlatır."""
    if len(veri) > EN_BUYUK_BAYT:
        raise GoruntuHatasi("Dosya 10 MB'tan büyük. Lütfen daha küçük bir görüntü yükleyin.")

    try:
        with Image.open(io.BytesIO(veri)) as kontrol:
            kontrol.verify()
            bicim = kontrol.format
        img = Image.open(io.BytesIO(veri))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception:
        raise GoruntuHatasi(
            "Dosya açılamadı. Bozuk olabilir ya da desteklenmeyen bir biçimde (örneğin iPhone'un HEIC biçimi). "
            "Lütfen JPG ya da PNG olarak kaydedip yeniden yükleyin."
        ) from None

    if bicim not in ("JPEG", "PNG"):
        raise GoruntuHatasi("Yalnızca JPG ve PNG dosyaları kabul edilir.")

    if min(img.size) < EN_KUCUK_KENAR:
        raise GoruntuHatasi(
            f"Görüntü çok küçük ({img.size[0]}×{img.size[1]}). "
            f"Kısa kenarı en az {EN_KUCUK_KENAR} piksel olmalı."
        )

    gri = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2GRAY)
    if laplace_varyansi(gri) < BULANIKLIK_ESIGI:
        raise GoruntuHatasi("Görüntü bulanık görünüyor. Kamerayı sabit tutup lezyona netleyerek yeniden çekin.")

    return img