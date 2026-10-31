import argparse
import os
from dataset import build_dataset
import loaders

p = argparse.ArgumentParser()
p.add_argument("--seed", type=int, default=42)
p.add_argument("--only", nargs="*", choices=["pg", "redis", "mongo",
               "neo4j", "es"], help="загрузить только в указанные хранилища")
a = p.parse_args()

print("Создание датасета в памяти...")
# Генерируем данные (dataset.py)
ds = build_dataset(seed=a.seed)
print("Сгенерировано записей:", {k: len(v) for k, v in ds.items()})

env = os.environ.get
targets = a.only or ["pg", "redis", "mongo", "neo4j", "es"]

if "pg" in targets:
    loaders.load_pg(ds, env(
        "PG_LOADER_DSN", "host=postgres port=5432 dbname=practice_db user=app_loader password=loader_pw"))
if "redis" in targets:
    loaders.load_redis(ds, env("REDIS_HOST", "redis"), int(env("REDIS_PORT", "6379")), env("REDIS_PASSWORD", None))
if "mongo" in targets:
    loaders.load_mongo(ds, env("MONGO_URI", "mongodb://mongo:27017"))
if "neo4j" in targets:
    loaders.load_neo4j(ds, env("NEO4J_URI", "bolt://neo4j:7687"),
                       env("NEO4J_USER", "neo4j"), env("NEO4J_PASSWORD", "password"))
if "es" in targets:
    loaders.load_es(ds, env("ES_URL", "http://elasticsearch:9200"))
