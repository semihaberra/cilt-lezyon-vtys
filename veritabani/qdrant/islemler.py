# DBR-95: teshis dagilimi, DBR-104: anlik yedek (Bolum 8.7 Surum B, deneme)
import os
from dotenv import load_dotenv
from qdrant_client import QdrantClient

load_dotenv()
c = QdrantClient(url="http://localhost:6333", api_key=os.getenv("QDRANT_ANAHTAR"),
                 timeout=600)

if __name__ == "__main__":
    # Teshis dagilimi
    sonuc = c.facet("vakalar", key="teshis_kod", limit=20, exact=True)
    print("Teshis dagilimi (teshis_kod):")
    for h in sonuc.hits:
        print(f"  {h.value:30s} {h.count}")

    # Anlik yedek (snapshot)
    bagli = {a.alias_name: a.collection_name for a in c.get_aliases().aliases}
    ad = bagli.get("vakalar")
    if ad is None:
        raise SystemExit("HATA: 'vakalar' takma adi bulunamadi")
    snap = c.create_snapshot(ad)
    print("\nYedek olusturuldu:", snap.name, "-> koleksiyon:", ad)