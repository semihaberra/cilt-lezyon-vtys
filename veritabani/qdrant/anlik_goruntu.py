# FR-55 (yedekleme) Qdrant tarafi: koleksiyonun anlik goruntusunu (snapshot) alir ve baska bir Qdrant'a yukler.
# Ayni arac Dilara gibi kendi makinesinde gercek veriyle calismak isteyenler icin de kullanilir.
#
# Anlik goruntu al (kendi makinende, Qdrant acikken; yazma anahtari = .env'deki QDRANT_ANAHTAR):
#     python -m veritabani.qdrant.anlik_goruntu al
#     -> veri/yedek/<ad>.snapshot ve <ad>.snapshot.json (sayilar + sha256) olusur
# Baska bir Qdrant'a yukle (hedefin .env'indeki QDRANT_URL ve YAZMA anahtari gerekir):
#     python -m veritabani.qdrant.anlik_goruntu yukle veri/yedek/<ad>.snapshot
#     -> koleksiyon geri yuklenir, sayilar .json ile karsilastirilir, DOGRULAMADAN SONRA 'vakalar' takma adi baglanir
#     (.json dogrulama dosyasi ZORUNLU; hedef koleksiyon zaten varsa reddeder, bilerek yazmak icin --uzerine-yaz;
#      takma adin gosterdigi aktif koleksiyonun uzerine --uzerine-yaz ile bile yazilmaz)
# Anlik goruntu dosyasi yuzlerce MB olabilir: depoya (git) EKLEME, Drive gibi bir yerden paylas.
import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv()          # .env: QDRANT_URL, QDRANT_ANAHTAR (URL okunmadan once yuklenmeli)

URL = os.getenv("QDRANT_URL", "http://127.0.0.1:6333").rstrip("/")
VARSAYILAN_KLASOR = Path("veri/yedek")
TAKMA_AD = "vakalar"


def _basliklar() -> dict:
    return {"api-key": os.environ["QDRANT_ANAHTAR"]} if os.getenv("QDRANT_ANAHTAR") else {}


def _istek(yontem: str, yol: str, **kw):
    kw.setdefault("timeout", None)
    try:
        r = httpx.request(yontem, f"{URL}{yol}", headers=_basliklar(), **kw)
    except httpx.HTTPError as e:
        sys.exit(f"HATA: Qdrant'a ulasilamadi ({URL}): {e}. Docker'da qdrant acik mi?")
    if r.status_code in (401, 403):
        sys.exit("HATA: Qdrant anahtari reddedildi. Anlik goruntu almak ve yuklemek icin YAZMA anahtari "
                 "(.env'deki QDRANT_ANAHTAR) gerekir; okuma anahtari yetmez.")
    if r.status_code >= 400:
        sys.exit(f"HATA: {yontem} {yol} -> {r.status_code}: {r.text[:300]}")
    return r


def _say(koleksiyon: str, kopya: bool | None = None) -> int:
    govde = {"exact": True}
    if kopya is not None:
        govde["filter"] = {"must": [{"key": "kopya_mi", "match": {"value": kopya}}]}
    return _istek("POST", f"/collections/{koleksiyon}/points/count", json=govde).json()["result"]["count"]


def _sayilar(koleksiyon: str) -> dict:
    toplam, kopya = _say(koleksiyon), _say(koleksiyon, True)
    return {"toplam": toplam, "kopya": kopya, "aranabilir": toplam - kopya}


def _surum() -> str:
    try:
        return str(_istek("GET", "/").json().get("version", "?"))
    except Exception:
        return "?"


def _gercek_ad(ad: str) -> str:
    # 'vakalar' bir takma ad olabilir (vakalar -> vakalar_v4); anlik goruntu gercek koleksiyondan alinir
    for a in _istek("GET", "/aliases").json()["result"]["aliases"]:
        if a["alias_name"] == ad:
            return a["collection_name"]
    return ad


def _sha256(yol: Path) -> str:
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for parca in iter(lambda: f.read(1 << 20), b""):
            h.update(parca)
    return h.hexdigest()


def _git_uyarisi(klasor: Path):
    try:
        r = subprocess.run(["git", "check-ignore", "-q", str(klasor / "x.snapshot")], capture_output=True)
    except OSError:
        return
    if r.returncode == 1:
        print(f"UYARI: {klasor} git tarafindan yok sayilmiyor. Anlik goruntuyu commit'leme; "
              f".gitignore'a '{klasor.as_posix()}/' satirini ekle.")


def al(koleksiyon: str, klasor: Path) -> Path:
    gercek = _gercek_ad(koleksiyon)
    sayilar = _sayilar(gercek)
    print(f"Koleksiyon: {gercek}  {sayilar}")
    klasor.mkdir(parents=True, exist_ok=True)
    _git_uyarisi(klasor)
    ad = _istek("POST", f"/collections/{gercek}/snapshots", params={"wait": "true"}).json()["result"]["name"]
    print(f"Anlik goruntu olusturuldu: {ad}. Indiriliyor...")
    hedef = klasor / ad
    with httpx.stream("GET", f"{URL}/collections/{gercek}/snapshots/{ad}", timeout=None,
                      headers=_basliklar()) as r:
        if r.status_code >= 400:
            sys.exit(f"HATA: indirme basarisiz: {r.status_code}")
        with open(hedef, "wb") as f:
            for parca in r.iter_bytes(1 << 20):
                f.write(parca)
    meta = {"koleksiyon": gercek, "qdrant_surumu": _surum(), "zaman": datetime.datetime.now().isoformat(timespec="seconds"),
            "boyut_bayt": hedef.stat().st_size, "sha256": _sha256(hedef), **sayilar}
    Path(str(hedef) + ".json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    # sunucuda birikmesin
    _istek("DELETE", f"/collections/{gercek}/snapshots/{ad}", params={"wait": "true"})
    print(f"Hazir: {hedef} ({meta['boyut_bayt'] / 1e6:.0f} MB)\nSayilar ve sha256: {hedef}.json")
    return hedef


def _koleksiyon_var(ad: str) -> bool:
    return bool(_istek("GET", f"/collections/{ad}/exists").json()["result"]["exists"])


def _alias_hedefi(takma_ad: str) -> str | None:
    mevcut = {a["alias_name"]: a["collection_name"]
              for a in _istek("GET", "/aliases").json()["result"]["aliases"]}
    return mevcut.get(takma_ad)


GEREKLI_META = ("koleksiyon", "sha256", "toplam", "kopya", "aranabilir")


def yukle(dosya: Path, koleksiyon: str | None, takma_ad: str, uzerine_yaz: bool = False):
    # 1) Dogrulama bilgisi (.json) ZORUNLU: sha256 ve beklenen sayilar olmadan hicbir sey yuklenmez,
    #    dogrulanmamis bir koleksiyon takma ada baglanmaz.
    meta_yolu = Path(str(dosya) + ".json")
    if not meta_yolu.exists():
        sys.exit(f"HATA: {meta_yolu.name} bulunamadi. Anlik goruntu, sha256 ve kayit sayilarini "
                 "dogrulayan .json dosyasi olmadan yuklenmez; ikisini birlikte paylas/indir.")
    try:
        meta = json.loads(meta_yolu.read_text(encoding="utf-8"))
    except ValueError:
        sys.exit(f"HATA: {meta_yolu.name} okunamadi (gecerli JSON degil).")
    eksik = [k for k in GEREKLI_META if k not in meta]
    if eksik:
        sys.exit(f"HATA: {meta_yolu.name} icinde eksik alan(lar): {', '.join(eksik)}. Yeniden olustur.")
    if _sha256(dosya) != meta["sha256"]:
        sys.exit("HATA: dosya bozuk ya da eksik inmis (sha256 .json ile uyusmuyor). Yeniden indir.")
    if meta.get("qdrant_surumu") not in (None, "?", _surum()):
        print(f"UYARI: anlik goruntu Qdrant {meta['qdrant_surumu']} ile alinmis, bu sunucu {_surum()}. "
              "Ayni surumde (docker-compose.yml) calistirmak en guvenlisi.")
    hedef = koleksiyon or meta["koleksiyon"]
    mevcut_alias = _alias_hedefi(takma_ad)
    # 2) Takma adin su an gosterdigi (aktif) koleksiyonun uzerine HICBIR kosulda yazilmaz,
    #    --uzerine-yaz ile bile: yukleme sonrasi dogrulama basarisiz olsa da aktif veri bozulmus olurdu.
    if hedef == mevcut_alias:
        sys.exit(f"HATA: '{hedef}' su an '{takma_ad}' takma adiyla kullaniliyor (aktif koleksiyon), "
                 "uzerine yazilmaz; --uzerine-yaz ile de olmaz. Yeni bir ad ver "
                 f"(--koleksiyon {hedef}_yeni); dogrulama gecince takma ad ona baglanir.")
    # 3) Takma adla kullanilmayan ama var olan koleksiyon yalnizca bilerek (--uzerine-yaz) ezilir.
    if _koleksiyon_var(hedef) and not uzerine_yaz:
        sys.exit(f"HATA: '{hedef}' koleksiyonu zaten var, uzerine yazilmaz. Yeni bir ad ver "
                 f"(--koleksiyon {hedef}_yeni) ya da bilerek yazmak icin --uzerine-yaz ekle.")
    print(f"'{hedef}' koleksiyonu geri yukleniyor...")
    with open(dosya, "rb") as f:
        _istek("POST", f"/collections/{hedef}/snapshots/upload", params={"priority": "snapshot", "wait": "true"},
               files={"snapshot": (dosya.name, f)})
    sayilar = _sayilar(hedef)
    print(f"Yuklendi: {hedef}  {sayilar}")
    # Takma ad, sayilar dogrulanmadan DEGISTIRILMEZ. Sayilar tutmazsa koleksiyon silinmez, takma ad yerinde kalir.
    beklenen = {k: meta[k] for k in ("toplam", "kopya", "aranabilir")}
    if sayilar != beklenen:
        sys.exit(f"HATA: sayilar uyusmuyor. Beklenen {beklenen}, bulunan {sayilar}. "
                 f"'{takma_ad}' takma adi degistirilmedi (hala '{mevcut_alias}'). '{hedef}' koleksiyonunu "
                 "incele; gerekirse elle sil.")
    print("Dogrulama tamam: sayilar anlik goruntuyle ayni.")
    if not _alias_var(takma_ad, hedef):
        _istek("POST", "/collections/aliases", json={"actions": [
            {"create_alias": {"collection_name": hedef, "alias_name": takma_ad}}]})
    print(f"Takma ad '{takma_ad}' -> '{hedef}'")


def _alias_var(takma_ad: str, hedef: str) -> bool:
    mevcut = {a["alias_name"]: a["collection_name"] for a in _istek("GET", "/aliases").json()["result"]["aliases"]}
    if takma_ad in mevcut and mevcut[takma_ad] != hedef:
        # takma ad baska koleksiyona bakiyorsa tek islemde degistir
        _istek("POST", "/collections/aliases", json={"actions": [
            {"delete_alias": {"alias_name": takma_ad}},
            {"create_alias": {"collection_name": hedef, "alias_name": takma_ad}}]})
        return True
    return mevcut.get(takma_ad) == hedef


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    alt = p.add_subparsers(dest="komut", required=True)
    a = alt.add_parser("al", help="anlik goruntu al ve indir")
    a.add_argument("koleksiyon", nargs="?", default=TAKMA_AD, help="koleksiyon ya da takma ad (varsayilan vakalar)")
    a.add_argument("--klasor", type=Path, default=VARSAYILAN_KLASOR)
    y = alt.add_parser("yukle", help="anlik goruntuyu bu Qdrant'a yukle")
    y.add_argument("dosya", type=Path)
    y.add_argument("--koleksiyon", default=None, help="hedef koleksiyon adi (varsayilan: anlik goruntudeki ad)")
    y.add_argument("--takma-ad", default=TAKMA_AD)
    y.add_argument("--uzerine-yaz", action="store_true",
                   help="hedef koleksiyon zaten varsa uzerine yaz (varsayilan: reddet)")
    s = p.parse_args()
    if s.komut == "al":
        al(s.koleksiyon, s.klasor)
    else:
        if not s.dosya.exists():
            sys.exit(f"HATA: {s.dosya} bulunamadi")
        yukle(s.dosya, s.koleksiyon, s.takma_ad, s.uzerine_yaz)


if __name__ == "__main__":
    main()
