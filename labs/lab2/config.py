import os
from pathlib import Path

SERVICE_PUBLIC_KEY = Path(os.environ["SERVICE_PUBLIC_KEY_FILE"]).read_bytes()
PG_DSN = os.environ["PG_DSN"]
NEO4J_URI = os.environ["NEO4J_URI"]
NEO4J_USER = os.environ["NEO4J_USER"]
NEO4J_PASSWORD = os.environ["NEO4J_PASSWORD"]
MONGO_URI = os.environ["MONGO_URI"]
