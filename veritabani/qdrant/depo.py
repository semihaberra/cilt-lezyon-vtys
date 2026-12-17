# NFR-32: VakaDeposu arayuzunun Qdrant uygulamasi
# DBR-100: toplu_yukle, DBR-101: guncelle / sil, eslestirme: kimlikler / esitleme_raporu
import math
import os
import uuid
from typing import Any, Iterable
import httpx
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m
from veritabani.depo import VakaDeposu, Filtre, Sonuc
from veritabani.qdrant.hata import korumali

load_dotenv()

VEKTOR_ADLARI = ("clip", "biomedclip")
VEKTOR_BOYUTU = 512
NORM_TOLERANS = 1e-3   # yukle.py ile ayni
AD_ALANI = uuid.UUID("6f1c2a52-0000-4000-8000-000000000000")  # yukle.py ile ayni sabit


def nokta_id(goruntu_id: str) -> str:
    # Sabit kimlik: ayni goruntu tekrar yuklenince cogalmaz, ustune yazilir (DBR-106)
    return str(uuid.uuid5(AD_ALANI, str(goruntu_id)))


def _temiz(v):
    if v is None:
        return None
    if hasattr(v, "item"):          # numpy turleri
        v = v.item()
    if isinstance(v, float) and v != v:   # NaN -> None
        return None
    return v


def _payload(kayit: dict) -> dict:
    p = {k: _temiz(v) for k, v in kayit.items() if k != "vektorler"}
    if p.get("yas") is not None:
        p["yas"] = int(p["yas"])
    for k in ("kotu_huylu", "dosya_var", "kopya_mi"):
        if p.get(k) is not None:
            p[k] = bool(p[k])
    return p


def _vektorler(vektorler: dict) -> dict:
    bilinmeyen = set(vektorler) - set(VEKTOR_ADLARI)
    if bilinmeyen:
        raise ValueError(f"Bilinmeyen vektor adi: {sorted(bilinmeyen)}")
    cikti = {}
    for ad, v in vektorler.items():
        v = [float(x) for x in v]
        if len(v) != VEKTOR_BOYUTU:
            raise ValueError(f"{ad} vektoru {VEKTOR_BOYUTU} boyutlu olmali, {len(v)} geldi")
        if not all(math.isfinite(x) for x in v):
            raise ValueError(f"{ad} vektorunde NaN/sonsuz deger var")
        norm = math.sqrt(sum(x * x for x in v))
        if abs(norm - 1.0) > NORM_TOLERANS:
            raise ValueError(f"{ad} vektoru birim uzunlukta olmali, norm {norm:.4f}")
        cikti[ad] = v
    return cikti


class QdrantDeposu(VakaDeposu):
    def __init__(self, koleksiyon="vakalar", istemci=None, *, salt_okuma=False):
        # salt_okuma=True: QDRANT_OKUMA_ANAHTARI ile baglanir (NFR-35/DBR-116); arama
        # ekranlari bunu kullanir. Varsayilan yazma anahtari: yukleme/guncelleme betikleri
        # icin. Anahtar tanimli degilse yazma anahtarina SESSIZCE dusulmez.
        anahtar = os.getenv("QDRANT_ANAHTAR")
        if salt_okuma and istemci is None:
            anahtar = os.getenv("QDRANT_OKUMA_ANAHTARI")
            if not anahtar:
                raise ValueError("salt_okuma=True icin QDRANT_OKUMA_ANAHTARI tanimli olmali (.env)")
        self.salt_okuma = salt_okuma
        self.c = istemci or QdrantClient(
            url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"),
            api_key=anahtar,
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=10))
        self.koleksiyon = koleksiyon
        self.kopyalari_dahil = False   # DBR-45: kopya goruntuler aramada kullanilmaz

    def _filtre(self, f: Filtre) -> m.Filter:
        must, must_not = [], []
        if f.yas_min is not None or f.yas_max is not None:
            must.append(m.FieldCondition(
                key="yas", range=m.Range(gte=f.yas_min, lte=f.yas_max)))
        if f.cinsiyet:
            must.append(m.FieldCondition(
                key="cinsiyet_kod", match=m.MatchValue(value=f.cinsiyet)))
        if f.bolge:
            must.append(m.FieldCondition(
                key="bolge_kod", match=m.MatchValue(value=f.bolge)))
        if f.teshisler:
            must.append(m.FieldCondition(
                key="teshis_kod", match=m.MatchAny(any=f.teshisler)))
        if f.haric_lezyon:  # FR-06
            must_not.append(m.FieldCondition(
                key="lezyon_id", match=m.MatchValue(value=f.haric_lezyon)))
        if f.haric_hasta:
            must_not.append(m.FieldCondition(
                key="hasta_id", match=m.MatchValue(value=f.haric_hasta)))
        if getattr(f, "yalniz_bilinen", False):  # teshisi bilinmeyen (unknown) vakalar hariç
            must_not.append(m.FieldCondition(
                key="teshis_kod", match=m.MatchValue(value="unknown")))
        if not self.kopyalari_dahil:
            must_not.append(m.FieldCondition(
                key="kopya_mi", match=m.MatchValue(value=True)))
        return m.Filter(must=must or None, must_not=must_not or None)

    def _sonuc(self, p) -> Sonuc:
        d = p.payload
        return Sonuc(goruntu_id=d["goruntu_id"], lezyon_id=d["lezyon_id"],
                     benzerlik=p.score, teshis=d.get("teshis") or "bilinmiyor",
                     kotu_huylu=d["kotu_huylu"], yas=d.get("yas"),
                     cinsiyet=d.get("cinsiyet") or "bilinmiyor",
                     bolge=d.get("bolge") or "bilinmiyor",
                     dosya_yolu=d.get("dosya_yolu"))

    @korumali
    def ara(self, vektor, model: str, k: int, filtre: Filtre) -> list[Sonuc]:
        r = self.c.query_points(
            self.koleksiyon, query=[float(x) for x in vektor], using=model,
            limit=k, query_filter=self._filtre(filtre),
            score_threshold=filtre.min_benzerlik,  # FR-26
            with_payload=True)
        return [self._sonuc(p) for p in r.points]

    @korumali
    def gruplu_ara(self, vektor, model: str, k: int, filtre: Filtre) -> list[Sonuc]:
        # DBR-93: lezyon basina tek sonuc
        r = self.c.query_points_groups(
            self.koleksiyon, query=[float(x) for x in vektor], using=model,
            group_by="lezyon_id", limit=k, group_size=1,
            query_filter=self._filtre(filtre),
            score_threshold=filtre.min_benzerlik,
            with_payload=True)
        return [self._sonuc(g.hits[0]) for g in r.groups]

    @korumali
    def rrf_ara_yerlesik(self, vektorler: dict, k: int, filtre: Filtre,
                         aday: int = 50, rrf_k: int = 60) -> list[Sonuc]:
        # DBR-96 (hizli yol): Qdrant'in yerlesik RRF'si, tek istekte iki modeli birlestirir.
        # Filtre HER prefetch'e verilir (ust duzey filtre prefetch'e uygulanmaz; yoksa kopya
        # kayitlar ve filtre disi vakalar adaya girer). Donen Sonuc.benzerlik kosinus degil
        # RRF puanidir; model basina sira/skor VERMEZ (bunun icin ortak rrf_ara kullanilir).
        bilinmeyen = set(vektorler) - set(VEKTOR_ADLARI)
        if bilinmeyen or not vektorler:
            raise ValueError(f"vektorler {VEKTOR_ADLARI} adlarindan en az birini icermeli")
        f = self._filtre(filtre)
        r = self.c.query_points(
            self.koleksiyon,
            prefetch=[m.Prefetch(query=[float(x) for x in v], using=ad, limit=aday, filter=f)
                      for ad, v in vektorler.items()],
            query=m.RrfQuery(rrf=m.Rrf(k=rrf_k)), limit=k, with_payload=True)
        return [self._sonuc(p) for p in r.points]

    @korumali
    def _yukle_parca(self, noktalar):
        # Ayni sabit kimlikle ekle-guncelle: yeniden deneme veriyi cogaltmaz (DBR-106)
        self.c.upsert(self.koleksiyon, points=noktalar, wait=True)

    def toplu_yukle(self, kayitlar: Iterable[Any], parca: int = 256) -> int:
        # DBR-100. Her kayit bir sozluk: payload alanlari + "goruntu_id" +
        # "vektorler": {"clip": [512 sayi], "biomedclip": [512 sayi]}
        yuklenen, tampon = 0, []
        for kayit in kayitlar:
            if not kayit.get("goruntu_id"):
                raise ValueError("Kayitta goruntu_id yok")
            vek = _vektorler(kayit.get("vektorler") or {})
            if set(vek) != set(VEKTOR_ADLARI):
                raise ValueError(f"{kayit['goruntu_id']}: iki vektor de gerekli {VEKTOR_ADLARI}")
            tampon.append(m.PointStruct(id=nokta_id(kayit["goruntu_id"]),
                                        vector=vek, payload=_payload(kayit)))
            if len(tampon) >= parca:
                self._yukle_parca(tampon)
                yuklenen += len(tampon)
                tampon = []
        if tampon:
            self._yukle_parca(tampon)
            yuklenen += len(tampon)
        return yuklenen

    @korumali
    def _var_mi(self, goruntu_id: str) -> bool:
        return bool(self.c.retrieve(self.koleksiyon, ids=[nokta_id(goruntu_id)],
                                    with_payload=False, with_vectors=False))

    @korumali
    def _guncelle(self, goruntu_id, payload, vektorler):
        pid = nokta_id(goruntu_id)
        if payload:
            self.c.set_payload(self.koleksiyon, payload=payload, points=[pid], wait=True)
        if vektorler:
            self.c.update_vectors(self.koleksiyon,
                                  points=[m.PointVectors(id=pid, vector=vektorler)], wait=True)

    def guncelle(self, goruntu_id: str, payload: dict | None = None,
                 vektorler: dict | None = None) -> bool:
        # DBR-101: yalniz verilen alanlar degisir; kayit yoksa False
        if not self._var_mi(goruntu_id):
            return False
        self._guncelle(goruntu_id, _payload(payload or {}), _vektorler(vektorler or {}))
        return True

    @korumali
    def _sil(self, goruntu_id):
        self.c.delete(self.koleksiyon, points_selector=m.PointIdsList(
            points=[nokta_id(goruntu_id)]), wait=True)

    def sil(self, goruntu_id: str) -> bool:
        # DBR-101: kayit yoksa False
        if not self._var_mi(goruntu_id):
            return False
        self._sil(goruntu_id)
        return True

    @korumali
    def kimlikler(self, *, kopyalar_dahil: bool = True, parca: int = 1000) -> set[str]:
        # Ortak arayuz: varsayilan kopyalar dahil tum goruntu_id'ler (eslestirme icin);
        # kopyalar_dahil=False ise yalniz kopya_mi olmayanlar
        filtre = None if kopyalar_dahil else self._kopyasiz()
        sonuc, sonraki = set(), None
        while True:
            noktalar, sonraki = self.c.scroll(
                self.koleksiyon, limit=parca, offset=sonraki, scroll_filter=filtre,
                with_payload=["goruntu_id"], with_vectors=False)
            sonuc.update(p.payload["goruntu_id"] for p in noktalar)
            if sonraki is None:
                return sonuc

    def esitleme_raporu(self, beklenen: Iterable[str]) -> dict:
        # beklenen: PostgreSQL'deki goruntu_id'ler. Iki taraf ayniysa tutarli=True
        b, q = set(beklenen), self.kimlikler()
        eksik, fazla = sorted(b - q), sorted(q - b)
        return {"beklenen": len(b), "qdrant": len(q), "eksik": eksik,
                "fazla": fazla, "tutarli": not eksik and not fazla}

    def _kopyasiz(self) -> m.Filter:
        return m.Filter(must_not=[m.FieldCondition(
            key="kopya_mi", match=m.MatchValue(value=True))])

    @staticmethod
    def _cift(a: dict, b: dict, benzerlik: float) -> dict:
        x, y = sorted((a["goruntu_id"], b["goruntu_id"]))
        return {"goruntu_a": x, "goruntu_b": y, "benzerlik": float(benzerlik),
                "ayni_lezyon": a["lezyon_id"] == b["lezyon_id"]}

    @korumali
    def olasi_kopya_ornek(self, model: str = "clip", ornek: int = 1000,
                          komsu: int = 3, esik: float = 0.99) -> list[dict]:
        # DBR-99 (hizli yol): Qdrant'in yerleske uzaklik matrisi islevi. `ornek` rastgele
        # nokta secilir, her birinin en yakin `komsu` komsusu alinir; esik ustu ciftler doner.
        r = self.c.search_matrix_pairs(self.koleksiyon, query_filter=self._kopyasiz(),
                                       sample=ornek, limit=komsu, using=model)
        ciftler = [p for p in r.pairs if p.score >= esik]
        kimlikler = list({str(i) for p in ciftler for i in (p.a, p.b)})
        if not kimlikler:
            return []
        ozet = {str(p.id): p.payload for p in self.c.retrieve(
            self.koleksiyon, ids=kimlikler, with_payload=["goruntu_id", "lezyon_id"])}
        sonuc = {}
        for p in ciftler:
            c = self._cift(ozet[str(p.a)], ozet[str(p.b)], p.score)
            sonuc[(c["goruntu_a"], c["goruntu_b"])] = c
        return sorted(sonuc.values(), key=lambda c: -c["benzerlik"])

    @korumali
    def olasi_kopyalar(self, model: str = "clip", esik: float = 0.99, *,
                       komsu_sayisi: int = 10, parca: int = 256) -> list[dict]:
        # DBR-99 (tum arsiv): her kayit icin toplu en yakin komsu sorgusu. Kopya
        # isaretli (kopya_mi) kayitlar dahil edilmez; ayni cift bir kez raporlanir.
        # komsu_sayisi: kaydin kendisi haric bakilan komsu sayisi (ortak arayuz)
        sonuc, sonraki = {}, None
        while True:
            noktalar, sonraki = self.c.scroll(
                self.koleksiyon, limit=parca, offset=sonraki,
                scroll_filter=self._kopyasiz(),
                with_payload=["goruntu_id", "lezyon_id"], with_vectors=[model])
            if noktalar:
                yanit = self.c.query_batch_points(self.koleksiyon, requests=[
                    m.QueryRequest(query=p.vector[model] if isinstance(p.vector, dict)
                                   else p.vector, using=model, limit=komsu_sayisi + 1,   # +1: kendisi
                                   filter=self._kopyasiz(), score_threshold=esik,
                                   with_payload=["goruntu_id", "lezyon_id"])
                    for p in noktalar])
                for p, y in zip(noktalar, yanit):
                    for h in y.points:
                        if h.payload["goruntu_id"] != p.payload["goruntu_id"]:
                            c = self._cift(p.payload, h.payload, h.score)
                            sonuc[(c["goruntu_a"], c["goruntu_b"])] = c
            if sonraki is None:
                return sorted(sonuc.values(), key=lambda c: -c["benzerlik"])

    @korumali
    def say(self, kopyalar_dahil: bool = False) -> int:
        # Varsayilan: aranabilir (kopyasiz) kayit. Yonetici istatistigi (FR-56): True
        filtre = None if kopyalar_dahil else m.Filter(must_not=[m.FieldCondition(
            key="kopya_mi", match=m.MatchValue(value=True))])
        return self.c.count(self.koleksiyon, count_filter=filtre, exact=True).count
