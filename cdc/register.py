"""Register the CDC connectors with Kafka Connect. Run from the project directory."""
import argparse
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError

PREFIX = "practice.public."
TABLES = "university institute department specialty department_specialty student_group student student_course lecture_course lecture lecture_material schedule attendance".split()


def request(url, data, method="PUT"):
    req = Request(url, json.dumps(data).encode(), {"Content-Type": "application/json"}, method=method)
    try:
        with urlopen(req, timeout=120) as response:
            return response.read()
    except HTTPError as exc:
        raise RuntimeError(exc.read().decode()) from exc


def register(name, cls, **config):
    config.update({"connector.class": cls, "tasks.max": "1"})
    request("http://localhost:18083/connectors/" + name + "/config", config)
    print(name)


def lab4():
    register("postgres-source", "io.debezium.connector.postgresql.PostgresConnector", **{
        "database.hostname": "postgres", "database.user": "cdc_reader", "database.password": "cdc_pw",
        "database.dbname": "practice_db", "plugin.name": "pgoutput", "publication.name": "pub",
        "publication.autocreate.mode": "disabled", "slot.name": "practice_slot", "topic.prefix": "practice",
        "snapshot.mode": "initial", "table.include.list": ",".join("public[.]" + t for t in TABLES),
        "schema.name.adjustment.mode": "avro"})
    # One physical index per topic. The API reads materials through the existing name.
    request("http://localhost:19200/_index_template/practice-materials", {
        "index_patterns": [PREFIX + "lecture_material"], "template": {
            "aliases": {"lecture_materials": {}}, "mappings": {"properties": {
                "content_text": {"type": "text", "analyzer": "russian"}, "lecture_id": {"type": "keyword"}}}}})
    register("elastic-sink", "io.confluent.connect.elasticsearch.ElasticsearchSinkConnector", **{
        "connection.url": "http://elasticsearch:9200", "topics": ",".join(PREFIX+t for t in TABLES),
        "schema.ignore": "true", "key.ignore": "false", "behavior.on.null.values": "DELETE",
        "transforms": "key,unwrap", "transforms.key.type": "practice.graph.DocumentKey",
        "transforms.unwrap.type": "io.debezium.transforms.ExtractNewRecordState",
        "transforms.unwrap.delete.tombstone.handling.mode": "tombstone"})
    register("redis-cards", "practice.cards.StudentCards", **{"topics": PREFIX+"student",
        "connect.redis.host": "redis", "connect.redis.port": "6379", "connect.redis.password": "mypassword",
        "connect.redis.kcql": "SELECT * FROM `practice.public.student` PK student_card_number"})


NODES = {
    "department": ("Department", "name"),
    "specialty": ("Specialty", "name code degree_level duration_years"),
    "student_group": ("StudentGroup", "name enrollment_year curator"),
    "student": ("Student", "last_name student_card_number"),
    "lecture_course": ("Course", "name semester is_elective total_hours"),
    "lecture": ("Lecture", "title type:lecture_type requires_equipment")}
# source label/column, relationship, destination label/column
EDGES = {
    "student": [("Student","id","MEMBER_OF","StudentGroup","group_id"), ("Student","id","BELONGS_TO","Department","department_id")],
    "student_group": [("StudentGroup","id","STUDIES","Specialty","specialty_id"), ("StudentGroup","id","BELONGS_TO","Department","department_id")],
    "lecture_course": [("Course","id","BELONGS_TO","Department","department_id"), ("Specialty","specialty_id","HAS_COURSE","Course","id")],
    "lecture": [("Course","course_id","HAS_LECTURE","Lecture","id")],
    "department_specialty": [("Department","department_id","HAS_SPECIALTY","Specialty","specialty_id")],
    "student_course": [("Student","student_id","ELECTED","Course","course_id")]}


def graph_query(table):
    parts = ["WITH __value AS e"]
    for left, a, rel, right, b in EDGES.get(table, []):
        parts.append(f"""CALL {{ WITH e MATCH (:{left} {{pg_id:e.before.{a}}})-[r:{rel}]->(:{right} {{pg_id:e.before.{b}}}) DELETE r }}
        FOREACH (_ IN CASE WHEN e.op='d' THEN [] ELSE [1] END |
            MERGE (a:{left} {{pg_id:e.after.{a}}}) MERGE (b:{right} {{pg_id:e.after.{b}}}) MERGE (a)-[:{rel}]->(b))
        WITH e""")
    if table in NODES:
        label, fields = NODES[table]
        props = []
        for field in fields.split():
            prop, source = (field.split(":") if ":" in field else (field, field))
            props.append(f"n.{prop}=e.after.{source}")
        parts.append(f"""CALL {{ WITH e MATCH (n:{label} {{pg_id:e.before.id}}) WHERE e.op='d' DETACH DELETE n }}
        FOREACH (_ IN CASE WHEN e.op='d' THEN [] ELSE [1] END |
          MERGE (n:{label} {{pg_id:e.after.id}}) SET {', '.join(props)})
        WITH e""")
    parts.append("""CALL { WITH e UNWIND e.schedule_ids AS id MATCH ()-[r:SCHEDULED {schedule_id:id}]->() DELETE r }
    FOREACH (p IN e.plans | MERGE (s:Student {pg_id:p.student}) MERGE (l:Lecture {pg_id:p.lecture})
      MERGE (s)-[r:SCHEDULED {schedule_id:p.schedule}]->(l) SET r.date=date(p.date), r.is_present=p.present)""")
    return "\n".join(parts)


def lab5():
    tables = sorted(set(NODES) | set(EDGES) | {"schedule", "attendance"})
    queries = {"neo4j.cypher.topic."+PREFIX+t: graph_query(t) for t in tables}
    register("neo4j-graph", "org.neo4j.connectors.kafka.sink.Neo4jConnector", **queries, **{
        "topics": ",".join(PREFIX+t for t in tables), "neo4j.uri": "bolt://neo4j:7687",
        "neo4j.authentication.type": "BASIC", "neo4j.authentication.basic.username": "neo4j",
        "neo4j.authentication.basic.password": "mysecretpassword", "transforms": "graph",
        "transforms.graph.type": "practice.graph.GraphEvent"})
    mongo = {"connection.uri":"mongodb://admin:secret@mongodb:27017/", "database":"university"}
    for name, tables, handler in [
            ("departments", ["department"], "com.mongodb.kafka.connect.sink.cdc.debezium.rdbms.postgres.PostgresHandler"),
            ("organization", "university institute department specialty department_specialty student_group student".split(), "practice.mongo.Organization")]:
        register("mongo-"+name, "com.mongodb.kafka.connect.MongoSinkConnector", **mongo, **{
            "collection":name, "topics":",".join(PREFIX+t for t in tables), "change.data.capture.handler":handler})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("lab", choices=["4", "5"])
    (lab4 if parser.parse_args().lab == "4" else lab5)()
