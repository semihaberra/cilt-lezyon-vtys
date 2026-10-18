# DBR-96: iki modelin sonuclarini RRF ile birlestirme (deneme)
import os
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

load_dotenv()
c = QdrantClient(url="http://localhost:6333", api_key=os.getenv("QDRANT_ANAHTAR"),
                 timeout=600)

# Koleksiyondan bir kaydin iki vektorunu al
nokta = c.scroll("vakalar", limit=1, with_vectors=True, with_payload=True)[0][0]
print("Sorgu kaydi:", nokta.payload["goruntu_id"])

r = c.query_points(
    "vakalar",
    prefetch=[
        m.Prefetch(query=nokta.vector["clip"], using="clip", limit=50),
        m.Prefetch(query=nokta.vector["biomedclip"], using="biomedclip", limit=50),
    ],
    query=m.FusionQuery(fusion=m.Fusion.RRF),
    limit=10,
    with_payload=True,
)
for p in r.points:
    print(round(p.score, 4), p.payload["goruntu_id"], p.payload["teshis"])