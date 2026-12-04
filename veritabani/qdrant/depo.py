# NFR-32: VakaDeposu arayuzunun Qdrant uygulamasi (TASLAK)
import os
import httpx
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m
from veritabani.depo import VakaDeposu, Filtre, Sonuc
from veritabani.qdrant.hata import korumali

load_dotenv()


class QdrantDeposu(VakaDeposu):
    def __init__(self, koleksiyon="vakalar"):
        self.c = QdrantClient(url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"),
                              api_key=os.getenv("QDRANT_ANAHTAR"),
                              limits=httpx.Limits(max_connections=10,
                                                  max_keepalive_connections=10))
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
    def toplu_yukle(self, kayitlar) -> int:
        raise NotImplementedError("Sonra yazilacak (DBR-100)")

    @korumali
    @korumali
    def say(self, kopyalar_dahil: bool = False) -> int:
        # Varsayilan: aranabilir (kopyasiz) kayit. Yonetici istatistigi (FR-56): True
        filtre = None if kopyalar_dahil else m.Filter(must_not=[m.FieldCondition(
            key="kopya_mi", match=m.MatchValue(value=True))])
        return self.c.count(self.koleksiyon, count_filter=filtre, exact=True).count