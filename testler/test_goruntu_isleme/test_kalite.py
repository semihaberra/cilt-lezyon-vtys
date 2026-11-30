"""goruntu_isleme/kalite.py için testler (FR-20, FR-23).

Çalıştırma (proje klasöründen):  python -m pytest testler/test_goruntu_isleme -v
"""
import io

import cv2
import numpy as np
import pytest
from PIL import Image

from goruntu_isleme.kalite import denetle, GoruntuHatasi, laplace_varyansi


def kodla(dizi, bicim="JPEG"):
    """NumPy dizisini bellekteki bir görüntü dosyasına (bayt) çevirir."""
    tampon = io.BytesIO()
    Image.fromarray(dizi).save(tampon, format=bicim)
    return tampon.getvalue()


@pytest.fixture
def dokulu():
    """Bol dokulu (net) 400x400 renkli test görüntüsü."""
    rng = np.random.default_rng(0)
    return rng.integers(0, 256, (400, 400, 3), dtype=np.uint8)


def test_net_jpg_kabul_edilir(dokulu):
    img = denetle(kodla(dokulu, "JPEG"))
    assert img.size == (400, 400)
    assert img.mode == "RGB"


def test_net_png_kabul_edilir(dokulu):
    assert denetle(kodla(dokulu, "PNG")).size == (400, 400)


def test_bulanik_reddedilir(dokulu):
    bulanik = cv2.GaussianBlur(dokulu, (0, 0), 8)
    with pytest.raises(GoruntuHatasi, match="bulanık"):
        denetle(kodla(bulanik))


def test_kucuk_reddedilir(dokulu):
    with pytest.raises(GoruntuHatasi, match="küçük"):
        denetle(kodla(dokulu[:150, :150]))


def test_bozuk_dosya_reddedilir(dokulu):
    with pytest.raises(GoruntuHatasi, match="açılamadı"):
        denetle(kodla(dokulu)[:500])


def test_goruntu_olmayan_dosya_reddedilir():
    with pytest.raises(GoruntuHatasi, match="açılamadı"):
        denetle("merhaba".encode())


def test_buyuk_dosya_reddedilir():
    with pytest.raises(GoruntuHatasi, match="10 MB"):
        denetle(bytes(11 * 1024 * 1024))


def test_desteklenmeyen_bicim_reddedilir(dokulu):
    with pytest.raises(GoruntuHatasi, match="JPG ve PNG"):
        denetle(kodla(dokulu, "GIF"))

def test_kucuk_goruntu_buyutulmeden_olculur(dokulu):
    gri = cv2.cvtColor(dokulu[:300, :300], cv2.COLOR_RGB2GRAY)
    assert laplace_varyansi(gri) == pytest.approx(cv2.Laplacian(gri, cv2.CV_64F).var())