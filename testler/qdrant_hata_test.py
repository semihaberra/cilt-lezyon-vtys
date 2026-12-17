# FR-66: Qdrant kapaliyken anlasilir hata, acilinca normal calisma
import time
from veritabani.qdrant.depo import QdrantDeposu
from veritabani.qdrant.hata import DepoHatasi

d = QdrantDeposu()
t0 = time.perf_counter()
try:
    print("Toplam:", d.say())
except DepoHatasi as e:
    print("DepoHatasi yakalandi:", e)
print("Sure: %.1f sn" % (time.perf_counter() - t0))