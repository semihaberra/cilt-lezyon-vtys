from dotenv import load_dotenv
import os
from qdrant_client import QdrantClient

load_dotenv()
c = QdrantClient(url="http://localhost:6333", api_key=os.getenv("QDRANT_ANAHTAR"))
print(c.get_collections())