import os
import httpx
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from qdrant_client import QdrantClient

load_dotenv()
c = QdrantClient(url="http://127.0.0.1:6333", api_key=os.getenv("QDRANT_ANAHTAR"),
                 limits=httpx.Limits(max_connections=10, max_keepalive_connections=10))
kim = pd.read_csv("veri/gercek/kimlikler.csv")["goruntu_id"]

for model in ("clip", "biomedclip"):
    v = np.load(f"veri/gercek/vektorler_{model}.npy")
    dogru, toplam, en_dusuk = 0, 0, 1.0
    for i in range(0, len(kim), 431):
        r = c.query_points("vakalar", query=v[i].tolist(), using=model,
                           limit=2, with_payload=True).points
        idler = {p.payload.get("goruntu_id") for p in r}
        dogru += kim[i] in idler
        toplam += 1
        en_dusuk = min(en_dusuk, r[0].score)
    print(f"{model:11s} kendini buldu: {dogru}/{toplam} | ilk sonuc en dusuk skor: {en_dusuk:.4f}")