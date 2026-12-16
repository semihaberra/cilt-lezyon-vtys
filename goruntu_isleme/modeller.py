"""
Görüntü ve metin vektörü üretimi.

Gereksinimler:
  FR-02  Yüklenen görüntü, veri setindekilerle aynı modelle vektöre dönüştürülür.
  FR-13  Farklı modeller (CLIP, BiomedCLIP) ayrı ayrı kullanılabilir.
  FR-22  Ön işleme: kısa kenar 224'e küçültülür, ortadan 224x224 kırpılır,
         renkler modelin eğitimdeki ortalama/sapma değerleriyle normalize edilir.
  FR-29  Metinden arama vektörü (aynı modelin metin kodlayıcısı).
  FR-50  Yeni model eklemek için MODELLER sözlüğüne bir satır eklemek yeterlidir.
  NFR-11 Tek görüntü CPU'da 2 saniyenin altında vektöre dönüştürülmelidir.

Bütün vektörler birim uzunluğa normalize edilir. Böylece iki vektörün iç çarpımı
doğrudan kosinüs benzerliğine eşit olur.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterable, Union

import numpy as np
import open_clip
import torch
from PIL import Image

GoruntuKaynagi = Union[bytes, bytearray, str, Path, Image.Image]


@dataclass(frozen=True)
class ModelTanimi:
    ad: str                 # Kısa ad: dosya adlarında ve veritabanında kullanılır
    open_clip_adi: str      # open_clip'teki mimari adı
    agirlik: str | None     # Ön eğitimli ağırlık etiketi (hf-hub modellerinde None)
    surum: str              # Model tablosundaki "sürüm" alanı (DBR-06)
    boyut: int              # Vektör boyutu (DBR-06, DBR-37)


MODELLER: dict[str, ModelTanimi] = {
    # OpenAI'nin orijinal CLIP ağırlıkları QuickGELU etkinleştirmesiyle eğitildi;
    # "-quickgelu" sürümü bu ağırlıklarla birebir uyumlu mimaridir.
    "clip": ModelTanimi(
        ad="clip",
        open_clip_adi="ViT-B-32-quickgelu",
        agirlik="openai",
        surum="ViT-B-32/openai",
        boyut=512,
    ),
    "biomedclip": ModelTanimi(
        ad="biomedclip",
        open_clip_adi="hf-hub:microsoft/BiomedCLIP-PubMedBERT_256-vit_base_patch16_224",
        agirlik=None,
        surum="BiomedCLIP-PubMedBERT_256-vit_base_patch16_224",
        boyut=512,
    ),
}


@dataclass
class YukluModel:
    tanim: ModelTanimi
    model: torch.nn.Module
    on_isleme: Callable[[Image.Image], torch.Tensor]
    tokenizer: Callable


@lru_cache(maxsize=None)
def yukle(ad: str) -> YukluModel:
    """Modeli bir kez yükler; sonraki çağrılarda bellekteki kopyayı döndürür."""
    if ad not in MODELLER:
        raise ValueError(f"Bilinmeyen model: {ad!r}. Seçenekler: {', '.join(MODELLER)}")
    tanim = MODELLER[ad]
    if tanim.agirlik:
        model, _, on_isleme = open_clip.create_model_and_transforms(
            tanim.open_clip_adi, pretrained=tanim.agirlik
        )
    else:
        model, _, on_isleme = open_clip.create_model_and_transforms(tanim.open_clip_adi)
    model.eval()
    tokenizer = open_clip.get_tokenizer(tanim.open_clip_adi)
    return YukluModel(tanim=tanim, model=model, on_isleme=on_isleme, tokenizer=tokenizer)


def _goruntu_ac(kaynak: GoruntuKaynagi) -> Image.Image:
    """Bayt dizisi (Streamlit yüklemesi), dosya yolu veya PIL görüntüsünü RGB'ye çevirir.
    Yüklenen görüntü yalnızca bellekte işlenir, diske yazılmaz (NFR-27)."""
    if isinstance(kaynak, Image.Image):
        return kaynak.convert("RGB")
    if isinstance(kaynak, (bytes, bytearray)):
        with Image.open(io.BytesIO(kaynak)) as img:
            return img.convert("RGB")
    with Image.open(kaynak) as img:
        return img.convert("RGB")


def _normalize(v: torch.Tensor) -> np.ndarray:
    v = v / v.norm(dim=-1, keepdim=True)
    return v.cpu().numpy().astype(np.float32)


@torch.inference_mode()
def goruntu_vektorleri(ad: str, kaynaklar: Iterable[GoruntuKaynagi]) -> np.ndarray:
    """Birden çok görüntüyü tek seferde vektöre çevirir. Çıktı: (n, boyut), float32."""
    m = yukle(ad)
    toplu = torch.stack([m.on_isleme(_goruntu_ac(k)) for k in kaynaklar])
    return _normalize(m.model.encode_image(toplu))


def goruntu_vektoru(ad: str, kaynak: GoruntuKaynagi) -> np.ndarray:
    """Tek görüntünün vektörü. Çıktı: (boyut,), float32, birim uzunlukta."""
    return goruntu_vektorleri(ad, [kaynak])[0]


@torch.inference_mode()
def metin_vektoru(ad: str, metin: str) -> np.ndarray:
    """Metin açıklamasından arama vektörü (FR-29). Çıktı: (boyut,), float32."""
    m = yukle(ad)
    belirtecler = m.tokenizer([metin])
    return _normalize(m.model.encode_text(belirtecler))[0]


if __name__ == "__main__":
    # Hızlı deneme ve NFR-11 ölçümü:
    #   python -m goruntu_isleme.modeller clip
    #   python -m goruntu_isleme.modeller biomedclip
    import sys
    import time

    ad = sys.argv[1] if len(sys.argv) > 1 else "clip"
    ornek = next(Path("veri/isic512/train").glob("*.jpg"))

    t0 = time.perf_counter()
    yukle(ad)
    t1 = time.perf_counter()
    goruntu_vektoru(ad, ornek.read_bytes())          # ısınma çağrısı
    t2 = time.perf_counter()
    v = goruntu_vektoru(ad, ornek.read_bytes())      # asıl ölçüm
    t3 = time.perf_counter()

    print(f"Model          : {ad} ({MODELLER[ad].surum})")
    print(f"Örnek görüntü  : {ornek.name}")
    print(f"Model yükleme  : {t1 - t0:.1f} sn (yalnızca ilk seferde)")
    print(f"İlk görüntü    : {t2 - t1:.3f} sn")
    print(f"Tek görüntü    : {t3 - t2:.3f} sn  (NFR-11 hedefi: < 2 sn)")
    print(f"Vektör boyutu  : {v.shape}, uzunluk = {np.linalg.norm(v):.4f}")

    mv = metin_vektoru(ad, "a dermoscopy image of a melanoma")
    print(f"Metin-görüntü kosinüs benzerliği: {float(v @ mv):.4f}")