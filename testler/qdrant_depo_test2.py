# FR-06, FR-26, FR-27: model secimi, skor esigi, lezyon haric tutma, teshis filtresi
import numpy as np
from veritabani.depo import Filtre
from veritabani.qdrant.depo import QdrantDeposu

d = QdrantDeposu()
rng = np.random.default_rng(7)
v = rng.normal(size=512)
v = v / np.linalg.norm(v)

# 1. Iki model farkli sonuc vermeli (vektorler farkli)
a = [s.goruntu_id for s in d.ara(v, "clip", 5, Filtre())]
b = [s.goruntu_id for s in d.ara(v, "biomedclip", 5, Filtre())]
print("clip      :", a)
print("biomedclip:", b)
print("Modeller farkli sonuc veriyor:", a != b)

# 2. Aynı lezyonu haric tutma (FR-06)
ilk = d.ara(v, "clip", 1, Filtre())[0]
print("\nIlk sonuc:", ilk.goruntu_id, ilk.lezyon_id)
sonra = d.ara(v, "clip", 20, Filtre(haric_lezyon=ilk.lezyon_id))
print("Haric tutulan lezyon sonuclarda var mi:",
      any(s.lezyon_id == ilk.lezyon_id for s in sonra))

# 3. Skor esigi (FR-26): esik cok yuksekse sonuc gelmemeli
print("\nEsik 0.99 ->", len(d.ara(v, "clip", 10, Filtre(min_benzerlik=0.99))), "sonuc (0 beklenir)")
print("Esik yok  ->", len(d.ara(v, "clip", 10, Filtre())), "sonuc (10 beklenir)")

# 4. Teshis filtresi (FR-27)
nev = d.ara(v, "clip", 5, Filtre(teshisler=["nevus"]))
print("\nTeshis filtresi 'nevus':", [(s.goruntu_id, s.teshis) for s in nev])