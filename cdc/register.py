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


if __name__ == '__main__':
    lab4()
