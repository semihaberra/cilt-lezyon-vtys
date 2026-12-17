import os
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as m

load_dotenv()
c = QdrantClient(url="http://localhost:6333", api_key=os.getenv("QDRANT_ANAHTAR"))

c.update_collection_aliases(change_aliases_operations=[
    m.CreateAliasOperation(
        create_alias=m.CreateAlias(collection_name="vakalar_test", alias_name="vakalar"))
])
print(c.get_aliases())