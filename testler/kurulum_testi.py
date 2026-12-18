"""Kurulum testi: PostgreSQL + pgvector, Qdrant ve CLIP modelinin çalıştığını doğrular.
Çalıştırma:  python kurulum_testi.py            (CLIP)
             python kurulum_testi.py --biomed   (BiomedCLIP de denenir)
"""
import os
import sys
import numpy as np
from dotenv import load_dotenv


def test_postgres():
    import psycopg
    from pgvector.psycopg import register_vector

    load_dotenv()
    dsn = os.environ["POSTGRES_DSN"]

    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        register_vector(conn)
        surum = conn.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'").fetchone()[0]
        a, b = np.array([1, 0, 0], dtype=np.float32), np.array([1, 1, 0], dtype=np.float32)
        uzaklik = conn.execute("SELECT %s::vector <=> %s::vector", (a, b)).fetchone()[0]
        print(f"[OK] PostgreSQL + pgvector {surum} çalışıyor (örnek kosinüs uzaklığı: {uzaklik:.4f})")


def test_qdrant():
    from qdrant_client import QdrantClient

    istemci = QdrantClient(url="http://localhost:6333")
    koleksiyonlar = istemci.get_collections().collections
    print(f"[OK] Qdrant çalışıyor ({len(koleksiyonlar)} koleksiyon var)")


def test_model(ad, pretrained):
    import torch
    import open_clip
    from PIL import Image

    model, _, on_isleme = open_clip.create_model_and_transforms(ad, pretrained=pretrained)
    model.eval()
    goruntu = on_isleme(Image.new("RGB", (224, 224), "white")).unsqueeze(0)
    with torch.no_grad():
        vektor = model.encode_image(goruntu)
    print(f"[OK] {ad} yüklendi, vektör boyutu: {vektor.shape[-1]}")


if __name__ == "__main__":
    adimlar = [("PostgreSQL", test_postgres), ("Qdrant", test_qdrant),
               ("CLIP", lambda: test_model("ViT-B-32", "openai"))]
    if "--biomed" in sys.argv:
        adimlar.append(("BiomedCLIP", lambda: test_model(
            "hf-hub:microsoft/BiomedCLIP-PubMedBERT_256-vit_base_patch16_224", None)))
    for ad, fonksiyon in adimlar:
        try:
            fonksiyon()
        except Exception as hata:
            print(f"[HATA] {ad}: {hata}")
