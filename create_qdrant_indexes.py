"""One-off script to create Qdrant payload indexes."""
from qdrant_client import QdrantClient
from qdrant_client.models import PayloadSchemaType
from dotenv import load_dotenv
import os

load_dotenv()

client = QdrantClient(url=os.getenv("QDRANT_URL"), api_key=os.getenv("QDRANT_API_KEY"))
client.create_payload_index("who_health_chunks", "topics_covered", PayloadSchemaType.KEYWORD)
client.create_payload_index("who_health_chunks", "countries_mentioned", PayloadSchemaType.KEYWORD)
client.create_payload_index("who_health_chunks", "source_type", PayloadSchemaType.KEYWORD)
client.create_payload_index("who_health_chunks", "topic", PayloadSchemaType.KEYWORD)
print("Indexes created successfully")
