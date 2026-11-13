import argparse
import os
from dataset import build_dataset
import loaders

p = argparse.ArgumentParser()
p.add_argument("--seed", type=int, default=42)
p.add_argument("--groups", type=int, default=40, help="число групп")
p.add_argument("--students-per-group", type=int, default=50, help="студентов в группе (40 × 50 = 2000)")
p.add_argument("--only", nargs="*", choices=["pg", "redis", "mongo",
               "neo4j", "es"], help="загрузить только в указанные хранилища")
a = p.parse_args()
if a.groups < 1 or a.students_per_group < 1:
    p.error("число групп и студентов в группе должно быть положительным")

env = os.environ
targets = a.only or ["pg", "redis", "mongo", "neo4j", "es"]
required = {
    "pg": ["PG_LOADER_DSN"],
    "redis": ["REDIS_HOST", "REDIS_PORT", "REDIS_PASSWORD"],
    "mongo": ["MONGO_URI"],
    "neo4j": ["NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD"],
    "es": ["ES_URL"],
}
missing = sorted({key for target in targets for key in required[target] if not env.get(key)})
if missing:
    p.error("не заданы переменные окружения: " + ", ".join(missing))

print("Создание датасета в памяти...")
# Генерируем данные (dataset.py)
ds = build_dataset(seed=a.seed, n_groups=a.groups, students_per_group=a.students_per_group)
print("Сгенерировано записей:", {k: len(v) for k, v in ds.items()})

if "pg" in targets:
    loaders.load_pg(ds, env["PG_LOADER_DSN"])
if "redis" in targets:
    loaders.load_redis(ds, env["REDIS_HOST"], int(env["REDIS_PORT"]), env["REDIS_PASSWORD"])
if "mongo" in targets:
    loaders.load_mongo(ds, env["MONGO_URI"])
if "neo4j" in targets:
    loaders.load_neo4j(ds, env["NEO4J_URI"], env["NEO4J_USER"], env["NEO4J_PASSWORD"])
if "es" in targets:
    loaders.load_es(ds, env["ES_URL"])
