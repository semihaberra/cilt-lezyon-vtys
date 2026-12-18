import numpy as np
from veritabani.depo import Filtre
from veritabani.qdrant.depo import QdrantDeposu

d = QdrantDeposu()
print("Toplam:", d.say())

rng = np.random.default_rng(1)
v = rng.normal(size=512)
v = v / np.linalg.norm(v)

for s in d.ara(v, "clip", 5, Filtre(yas_min=40, yas_max=60)):
    print(round(s.benzerlik, 3), s.goruntu_id, s.yas, s.teshis)

print("--- gruplu ---")
gruplu = d.gruplu_ara(v, "clip", 5, Filtre())
for s in gruplu:
    print(round(s.benzerlik, 3), s.goruntu_id, s.lezyon_id)
print("Benzersiz lezyon sayisi:", len({s.lezyon_id for s in gruplu}))
