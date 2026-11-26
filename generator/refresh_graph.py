"""Перестроить учебный граф из существующего журнала, сохранив UUID и отметки."""
import os

import psycopg2
from psycopg2.extras import RealDictCursor

from loaders import load_neo4j


def main():
    tables = {"departments": "department", "specialties": "specialty", "groups": "student_group",
              "students": "student", "lecture_courses": "lecture_course", "lectures": "lecture",
              "department_specialty": "department_specialty", "student_courses": "student_course",
              "schedules": "schedule", "attendances": "attendance"}
    with psycopg2.connect(os.environ["PG_LOADER_DSN"]) as conn:
        conn.set_session(isolation_level="REPEATABLE READ", readonly=True)
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            ds = {}
            for key, table in tables.items():
                cur.execute(f"SELECT * FROM {table}")
                ds[key] = cur.fetchall()
    load_neo4j(ds, os.environ["NEO4J_URI"], os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])


if __name__ == "__main__":
    main()
