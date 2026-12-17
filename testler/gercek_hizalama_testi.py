# Gercek hizalama testi: yuklenen her noktanin kimligi ve vektoru dogru satirla eslesiyor mu?
# Vektor klasoru yukle.py'ye verilenle AYNI olmali.
#   python testler/gercek_hizalama_testi.py [vektor_klasoru]   (varsayilan: veri/gercek)
import os
import sys

import httpx
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from qdrant_client import QdrantClient

KLASOR = sys.argv[1] if len(sys.argv) > 1 else "veri/gercek"
KOLEKSIYON = os.getenv("QDRANT_KOLEKSIYON", "vakalar")
ADIM = 431

load_dotenv()
c = QdrantClient(url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"),
                 api_key=os.getenv("QDRANT_OKUMA_ANAHTARI") or os.getenv("QDRANT_ANAHTAR"),
                 limits=httpx.Limits(max_connections=10, max_keepalive_connections=10))
kim = pd.read_csv(f"{KLASOR}/kimlikler.csv")["goruntu_id"]

hata = False
for model in ("clip", "biomedclip"):
    v = np.load(f"{KLASOR}/vektorler_{model}.npy")
    if len(v) != len(kim):
        sys.exit(f"HATA: {model}: {len(v)} vektor, {len(kim)} kimlik")
    dogru, toplam, en_dusuk = 0, 0, 1.0
    for i in range(0, len(kim), ADIM):
        r = c.query_points(KOLEKSIYON, query=v[i].tolist(), using=model,
                           limit=2, with_payload=True).points
        idler = {p.payload.get("goruntu_id") for p in r}
        dogru += kim.iloc[i] in idler
        toplam += 1
        if r:
            en_dusuk = min(en_dusuk, r[0].score)
    print(f"{model:11s} kendini buldu: {dogru}/{toplam} | ilk sonuc en dusuk skor: {en_dusuk:.4f}")
    hata |= dogru != toplam
sys.exit(1 if hata else 0)
