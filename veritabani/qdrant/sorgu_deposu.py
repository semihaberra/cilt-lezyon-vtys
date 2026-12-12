# DBR-110, FR-38: gecmis sorgularin vektorleri (sorgu_vektorleri koleksiyonu)
# Bir sorgu = tek nokta. Noktanin kimligi PostgreSQL'deki sorgu_id (tam sayi).
# Iki vektor ("clip", "biomedclip") ayni noktada tutulur; RRF ile birlestirilen
# sorgularda ikisi de dolu, tek modelli sorguda yalnizca biri dolu olur.
import os
from datetime import datetime, timezone
from typing import Mapping, Sequence
import httpx
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m
from veritabani.qdrant.depo import VEKTOR_ADLARI, VEKTOR_BOYUTU, _vektorler
from veritabani.qdrant.hata import korumali

load_dotenv()

AD = "sorgu_vektorleri"


def koleksiyonu_hazirla(istemci) -> bool:
    """Koleksiyon yoksa olusturur (iki adlandirilmis vektorle). Yeni olusturduysa True."""
    if istemci.collection_exists(AD):
        return False
    istemci.create_collection(AD, vectors_config={
        ad: m.VectorParams(size=VEKTOR_BOYUTU, distance=m.Distance.COSINE)
        for ad in VEKTOR_ADLARI})
    return True


class SorguDeposu:
    def __init__(self, istemci=None):
        self.c = istemci or QdrantClient(
            url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"),
            api_key=os.getenv("QDRANT_ANAHTAR"),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=10))

    @korumali
    def hazirla(self) -> bool:
        return koleksiyonu_hazirla(self.c)

    @korumali
    def kaydet(self, sorgu_id: int, vektorler: Mapping[str, Sequence[float]],
               **ek_alanlar) -> None:
        """Sorgu vektorlerini yazar. Ayni sorgu_id ile tekrar cagrilirsa ustune yazar.

        vektorler: {"clip": [...512], "biomedclip": [...512]} ya da yalnizca biri.
        ek_alanlar: payload'a eklenir (ornek: kullanici_id=3, k=10).
        """
        vek = _vektorler(dict(vektorler))
        if not vek:
            raise ValueError("En az bir vektor gerekli")
        payload = {"sorgu_id": int(sorgu_id), "modeller": sorted(vek),
                   "zaman": datetime.now(timezone.utc).isoformat(), **ek_alanlar}
        self.c.upsert(AD, wait=True, points=[
            m.PointStruct(id=int(sorgu_id), vector=vek, payload=payload)])

    @korumali
    def oku(self, sorgu_id: int) -> dict | None:
        """{"vektorler": {ad: [...]}, "payload": {...}} dondurur; yoksa None."""
        r = self.c.retrieve(AD, ids=[int(sorgu_id)], with_vectors=True, with_payload=True)
        if not r:
            return None
        vek = r[0].vector
        if not isinstance(vek, dict):   # tek isimsiz vektor gelirse (beklenmez)
            vek = {}
        return {"vektorler": {k: list(v) for k, v in vek.items()},
                "payload": dict(r[0].payload or {})}

    @korumali
    def sil(self, sorgu_id: int) -> None:
        self.c.delete(AD, points_selector=m.PointIdsList(points=[int(sorgu_id)]), wait=True)

    @korumali
    def say(self) -> int:
        return self.c.count(AD, exact=True).count
