import os

JWT_SECRET = os.environ["JWT_SECRET"]
PG_DSN = os.environ["PG_DSN"]
ES_URL = os.environ["ES_URL"]
NEO4J_URI = os.environ["NEO4J_URI"]
NEO4J_USER = os.environ["NEO4J_USER"]
NEO4J_PASSWORD = os.environ["NEO4J_PASSWORD"]
MONGO_URI = os.environ["MONGO_URI"]

LECTURE_TYPE = "Лекция"   # значение lecture.lecture_type (практики в отчёт не входят)
TOP_N = 10                # по ТЗ: 10 студентов с минимальным процентом посещения
