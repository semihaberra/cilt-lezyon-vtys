"""
Toplu vektör üretimi.

Gereksinimler:
  FR-11  Veri setinin vektörleri toplu olarak üretilir.
  FR-13  Her model için ayrı vektör dosyası.
  FR-51  --bastan ile bir modelin bütün vektörleri yeniden üretilir.
  NFR-13 İşlem kesilirse yeniden çalıştırıldığında kaldığı parçadan devam eder.

Kullanım:
  python -m goruntu_isleme.vektor_uret --model clip --en-fazla-parca 2   (deneme)
  python -m goruntu_isleme.vektor_uret --model clip
  python -m goruntu_isleme.vektor_uret --model biomedclip
  python -m goruntu_isleme.vektor_uret --model clip --bastan             (FR-51)

Çıktılar (veri/vektorler/ altında; veri/ klasörü depoya girmez):
  kimlikler.csv             satır sırası -> goruntu_id (iki model için ortak)
  <model>/parca_00000.npy   1.000 görüntülük parçalar
  vektorler_<model>.npy     bütün parçaların birleşimi: (görüntü sayısı, 512), float32
  vektorler_<model>.json    model bilgisi ve doğrulama sonuçları
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from goruntu_isleme.modeller import MODELLER, goruntu_vektorleri

VERI = Path("veri")
CIKTI = VERI / "vektorler"
PARCA_BOYU = 1000   # Kaldığı yerden devam etmenin birimi; değiştirilirse eski parçalar geçersiz olur
TOPLU_BOYU = 32     # Modele tek seferde verilen görüntü sayısı


def kimlikleri_hazirla() -> pd.DataFrame:
    """Üst veriyi okur, sabit bir sıraya koyar ve kimlikler.csv'yi yazar veya doğrular."""
    ust = pd.read_parquet(
        VERI / "ust_veri.parquet",
        columns=["goruntu_id", "dosya_yolu", "dosya_var", "kopya_asil_id"],
    )
    eksik = ust.loc[~ust["dosya_var"].astype(bool), "goruntu_id"]
    if len(eksik):
        raise SystemExit(
            f"{len(eksik)} görüntünün dosyası yok (örn. {list(eksik[:3])}). "
            "Önce veri_hazirla çıktısını kontrol et."
        )

    ust = ust.sort_values("goruntu_id").reset_index(drop=True)
    kimlikler = pd.DataFrame({"sira": ust.index, "goruntu_id": ust["goruntu_id"]})

    CIKTI.mkdir(parents=True, exist_ok=True)
    dosya = CIKTI / "kimlikler.csv"
    if dosya.exists():
        eski = pd.read_csv(dosya)
        if not eski["goruntu_id"].equals(kimlikler["goruntu_id"]):
            raise SystemExit(
                "kimlikler.csv mevcut üst veriyle uyuşmuyor; ust_veri.parquet değişmiş olabilir. "
                "veri/vektorler klasörünü silip baştan başla."
            )
    else:
        kimlikler.to_csv(dosya, index=False)
    return ust


def _tam_yol(yol: str) -> Path:
    """dosya_yolu proje klasörüne veya veri/ klasörüne göre yazılmış olabilir."""
    p = Path(yol)
    return p if p.is_absolute() or p.exists() else VERI / p


def _kaydet(dizi: np.ndarray, hedef: Path) -> None:
    """Önce geçici dosyaya yazar, sonra adını değiştirir. İşlem yazma sırasında
    kesilirse yarım dosya kalmaz, parça bir sonraki çalıştırmada yeniden üretilir."""
    gecici = hedef.with_suffix(".tmp")
    with open(gecici, "wb") as f:
        np.save(f, dizi)
    os.replace(gecici, hedef)


def uret(model: str, ust: pd.DataFrame, en_fazla_parca: int | None, bastan: bool) -> bool:
    """Eksik parçaları üretir. Hepsi tamamsa True döndürür."""
    klasor = CIKTI / model
    if bastan and klasor.exists():
        shutil.rmtree(klasor)
        print(f"[{model}] Eski parçalar silindi, baştan üretiliyor (FR-51).")
    klasor.mkdir(parents=True, exist_ok=True)

    yollar = [_tam_yol(y) for y in ust["dosya_yolu"]]
    if not yollar[0].exists():
        raise SystemExit(f"Görüntü dosyası bulunamadı: {yollar[0]}. dosya_yolu sütununu kontrol et.")

    n = len(yollar)
    parca_sayisi = (n + PARCA_BOYU - 1) // PARCA_BOYU
    hazir = sum((klasor / f"parca_{i:05d}.npy").exists() for i in range(parca_sayisi))
    print(f"[{model}] {n} görüntü, {parca_sayisi} parça; {hazir} parça zaten hazır.")

    yapilan = 0
    baslangic = time.perf_counter()
    for i in range(parca_sayisi):
        hedef = klasor / f"parca_{i:05d}.npy"
        if hedef.exists():
            continue
        if en_fazla_parca is not None and yapilan >= en_fazla_parca:
            print(f"[{model}] Deneme sınırı ({en_fazla_parca} parça) doldu, durduruldu.")
            return False

        bas, son = i * PARCA_BOYU, min((i + 1) * PARCA_BOYU, n)
        t0 = time.perf_counter()
        vektorler = np.concatenate([
            goruntu_vektorleri(model, yollar[j:min(j + TOPLU_BOYU, son)])
            for j in range(bas, son, TOPLU_BOYU)
        ])
        _kaydet(vektorler, hedef)
        yapilan += 1

        ortalama = (time.perf_counter() - baslangic) / yapilan
        kalan = parca_sayisi - (hazir + yapilan)
        print(
            f"[{model}] parça {i + 1}/{parca_sayisi} bitti "
            f"({time.perf_counter() - t0:.0f} sn), tahmini kalan süre {ortalama * kalan / 60:.0f} dk",
            flush=True,
        )
    return True


def kopya_kontrolu(tum: np.ndarray, ust: pd.DataFrame) -> dict:
    """Vektörlerin anlamlı olduğunu sınar: kopya görüntü çiftleri (aynı lezyon)
    rastgele çiftlerden belirgin şekilde daha benzer çıkmalıdır."""
    sira = pd.Series(ust.index, index=ust["goruntu_id"])
    ciftler = ust.dropna(subset=["kopya_asil_id"])
    a = ciftler["goruntu_id"].map(sira)
    b = ciftler["kopya_asil_id"].map(sira)
    gecerli = a.notna() & b.notna()
    a = a[gecerli].astype(int).to_numpy()
    b = b[gecerli].astype(int).to_numpy()
    kopya = (tum[a] * tum[b]).sum(axis=1)

    rng = np.random.default_rng(42)
    x = rng.integers(0, len(tum), 5000)
    y = rng.integers(0, len(tum), 5000)
    rastgele = (tum[x] * tum[y]).sum(axis=1)

    return {
        "kopya_cifti_sayisi": int(len(a)),
        "kopya_ciftleri_ortalama_benzerlik": round(float(kopya.mean()), 4),
        "kopya_ciftleri_en_dusuk_benzerlik": round(float(kopya.min()), 4),
        "rastgele_ciftler_ortalama_benzerlik": round(float(rastgele.mean()), 4),
    }


def birlestir(model: str, ust: pd.DataFrame) -> None:
    """Parçaları tek dosyada birleştirir ve doğrular."""
    parcalar = sorted((CIKTI / model).glob("parca_*.npy"))
    tum = np.concatenate([np.load(p) for p in parcalar])

    beklenen = (len(ust), MODELLER[model].boyut)
    if tum.shape != beklenen:
        raise SystemExit(f"Boyut hatalı: {tum.shape}, beklenen {beklenen}.")
    if not np.isfinite(tum).all():
        raise SystemExit("Vektörlerde NaN veya sonsuz değer var.")
    uzunluk = np.linalg.norm(tum, axis=1)
    if not np.allclose(uzunluk, 1.0, atol=1e-3):
        raise SystemExit(f"Normalize olmayan vektör var: uzunluk {uzunluk.min():.4f}–{uzunluk.max():.4f}.")

    _kaydet(tum, CIKTI / f"vektorler_{model}.npy")

    bilgi = {
        "model": model,
        "surum": MODELLER[model].surum,
        "boyut": MODELLER[model].boyut,
        "goruntu_sayisi": len(ust),
        "veri_tipi": "float32",
        "normalize": True,
        "benzerlik": "kosinus",
        "satir_sirasi": "kimlikler.csv (sira sütunu = satır numarası)",
        "olusturma_zamani": datetime.now().isoformat(timespec="seconds"),
        "dogrulama": kopya_kontrolu(tum, ust),
    }
    (CIKTI / f"vektorler_{model}.json").write_text(
        json.dumps(bilgi, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[{model}] Tamamlandı: {CIKTI / f'vektorler_{model}.npy'} {tum.shape}")
    print(json.dumps(bilgi["dogrulama"], ensure_ascii=False, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(description="Toplu vektör üretimi (FR-11, NFR-13)")
    ap.add_argument("--model", required=True, choices=list(MODELLER))
    ap.add_argument("--en-fazla-parca", type=int, default=None,
                    help="Deneme için yalnızca bu kadar yeni parça üret")
    ap.add_argument("--bastan", action="store_true",
                    help="Bu modelin eski parçalarını silip baştan üret (FR-51)")
    arg = ap.parse_args()

    ust = kimlikleri_hazirla()
    try:
        bitti = uret(arg.model, ust, arg.en_fazla_parca, arg.bastan)
    except KeyboardInterrupt:
        print(f"\n[{arg.model}] Durduruldu. Aynı komutu yeniden çalıştırınca kaldığı parçadan devam eder.")
        return
    if bitti:
        birlestir(arg.model, ust)


if __name__ == "__main__":
    main()