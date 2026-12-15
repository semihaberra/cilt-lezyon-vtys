# DBR-97: oneri aramasi (olumlu ve olumsuz ornekle) - deneme
import os
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

load_dotenv()
c = QdrantClient(url="http://localhost:6333", api_key=os.getenv("QDRANT_ANAHTAR"),
                 timeout=600)

noktalar = c.scroll("vakalar", limit=2, with_payload=True)[0]
olumlu, olumsuz = noktalar[0], noktalar[1]
print("Olumlu :", olumlu.payload["goruntu_id"], olumlu.payload["teshis"])
print("Olumsuz:", olumsuz.payload["goruntu_id"], olumsuz.payload["teshis"])

r = c.query_points(
    "vakalar",
    query=m.RecommendQuery(recommend=m.RecommendInput(
        positive=[olumlu.id], negative=[olumsuz.id])),
    using="clip",
    limit=5,
    with_payload=True,
)
print("\nOneri sonuclari:")
for p in r.points:
    print(round(p.score, 3), p.payload["goruntu_id"], p.payload["teshis"])
    assert p.payload["goruntu_id"] not in (olumlu.payload["goruntu_id"],
                                            olumsuz.payload["goruntu_id"])
print("\nOlumlu ve olumsuz kayitlar sonuclarda yok: tamam")