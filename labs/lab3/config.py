import os
from pathlib import Path

SERVICE_PUBLIC_KEY = Path(os.environ["SERVICE_PUBLIC_KEY_FILE"]).read_bytes()
NEO4J_URI = os.environ["NEO4J_URI"]
NEO4J_USER = os.environ["NEO4J_USER"]
NEO4J_PASSWORD = os.environ["NEO4J_PASSWORD"]
MONGO_URI = os.environ["MONGO_URI"]
REDIS_HOST = os.environ["REDIS_HOST"]
REDIS_PORT = int(os.environ["REDIS_PORT"])
REDIS_PASSWORD = os.environ["REDIS_PASSWORD"]

LECTURE_TYPE = "Лекция"
ACADEMIC_HOURS_PER_LECTURE = 2
