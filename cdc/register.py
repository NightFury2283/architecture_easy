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
#region
    # 1. PostgreSQL → Kafka. Регистрируем источник Debezium.
    # postgres-source — имя коннектора.
    # PostgresConnector — класс PostgreSQL-коннектора Debezium.
    # database.hostname — имя контейнера PostgreSQL.
    # database.user / password — учётные данные пользователя репликации.
    # database.dbname — база данных проекта.
    # plugin.name = pgoutput — встроенный плагин логического декодирования.
    # publication.name = pub — публикация, созданная SQL-скриптом по ТЗ.
    # publication.autocreate.mode = disabled — публикация уже создана.
    # slot.name — имя слота, сохраняющего позицию чтения WAL.
    # topic.prefix — префикс топиков: practice.public.<таблица>.
    # snapshot.mode = initial — сначала снимок таблиц, затем изменения WAL.
    # table.include.list — наши таблицы схемы public; [.] означает точку.
    # schema.name.adjustment.mode = avro — допустимые для Avro имена схем.
#endregion
    register("postgres-source", "io.debezium.connector.postgresql.PostgresConnector", **{
        "database.hostname": "postgres", "database.user": "cdc_reader", "database.password": "cdc_pw",
        "database.dbname": "practice_db", "plugin.name": "pgoutput", "publication.name": "pub",
        "publication.autocreate.mode": "disabled", "slot.name": "practice_slot", "topic.prefix": "practice",
        "snapshot.mode": "initial", "table.include.list": ",".join("public[.]" + t for t in TABLES),
        "schema.name.adjustment.mode": "avro"})
#region
    # 2. Elasticsearch. Создаём шаблон индекса материалов.
    # practice-materials — имя шаблона.
    # index_patterns — индекс, к которому применяется шаблон.
    # template — настройки будущего индекса.
    # aliases.lecture_materials — имя индекса для запросов ЛР1.
    # mappings.properties — описание типов полей.
    # content_text.type = text — полнотекстовый поиск по материалам.
    # content_text.analyzer = russian — обработка русского текста.
    # lecture_id.type = keyword — точное хранение ID лекции.
#endregion
    request("http://localhost:19200/_index_template/practice-materials", {
        "index_patterns": [PREFIX + "lecture_material"], "template": {
            "aliases": {"lecture_materials": {}}, "mappings": {"properties": {
                "content_text": {"type": "text", "analyzer": "russian"}, "lecture_id": {"type": "keyword"}}}}})
#region
    # 3. Kafka → Elasticsearch. Регистрируем приёмник.
    # elastic-sink — имя коннектора.
    # ElasticsearchSinkConnector — класс готового коннектора Elasticsearch.
    # connection.url — адрес Elasticsearch внутри Docker-сети.
    # topics — топики всех 13 прикладных таблиц по ТЗ.
    # schema.ignore = true — mapping определяется Elasticsearch и шаблоном.
    # key.ignore = false — ключ сообщения задаёт ID документа.
    # behavior.on.null.values = DELETE — пустое значение удаляет документ.
    # transforms = key,unwrap — сначала преобразуем ключ, затем значение.
    # transforms.key.type = DocumentKey — наш класс формирует ID документа.
    # transforms.unwrap.type = ExtractNewRecordState — извлекает поля строки.
    # delete.tombstone.handling.mode = tombstone — передаёт удаление
    # как сообщение с ключом и пустым значением для Elasticsearch Sink.
#endregion
    register("elastic-sink", "io.confluent.connect.elasticsearch.ElasticsearchSinkConnector", **{
        "connection.url": "http://elasticsearch:9200", "topics": ",".join(PREFIX+t for t in TABLES),
        "schema.ignore": "true", "key.ignore": "false", "behavior.on.null.values": "DELETE",
        "transforms": "key,unwrap", "transforms.key.type": "practice.graph.DocumentKey",
        "transforms.unwrap.type": "io.debezium.transforms.ExtractNewRecordState",
        "transforms.unwrap.delete.tombstone.handling.mode": "tombstone"})
#region
    # 4. Kafka → Redis. Регистрируем приёмник карточек студентов.
    # redis-cards — имя коннектора.
    # StudentCards — наш класс на основе Redis-коннектора Stream Reactor.
    # topics — только student, поскольку Redis хранит карточки студентов.
    # connect.redis.host — имя контейнера Redis.
    # connect.redis.port — внутренний порт Redis, 6379.
    # connect.redis.password — пароль из конфигурации Redis.
    # connect.redis.kcql — топик и ключевое поле для Stream Reactor.
    # Ключ student:<номер зачётки>, запись Hash и удаление карточки
    # реализованы в нашей задаче HashTask внутри StudentCards.java.
#endregion
    register("redis-cards", "practice.cards.StudentCards", **{"topics": PREFIX+"student",
        "connect.redis.host": "redis", "connect.redis.port": "6379", "connect.redis.password": "mypassword",
        "connect.redis.kcql": "SELECT * FROM `practice.public.student` PK student_card_number"})

#узлы Neo4j
NODES = {
    "department": ("Department", "name"),
    "specialty": ("Specialty", "name code degree_level duration_years"),
    "student_group": ("StudentGroup", "name enrollment_year curator"),
    "student": ("Student", "last_name student_card_number"),
    "lecture_course": ("Course", "name semester is_elective total_hours"),
    "lecture": ("Lecture", "title type:lecture_type requires_equipment")}
#рёбра Neo4j
EDGES = {
    "student": [("Student","id","MEMBER_OF","StudentGroup","group_id"), ("Student","id","BELONGS_TO","Department","department_id")],
    "student_group": [("StudentGroup","id","STUDIES","Specialty","specialty_id"), ("StudentGroup","id","BELONGS_TO","Department","department_id")],
    "lecture_course": [("Course","id","BELONGS_TO","Department","department_id"), ("Specialty","specialty_id","HAS_COURSE","Course","id")],
    "lecture": [("Course","course_id","HAS_LECTURE","Lecture","id")],
    "department_specialty": [("Department","department_id","HAS_SPECIALTY","Specialty","specialty_id")],
    "student_course": [("Student","student_id","ELECTED","Course","course_id")]}

# собирает текст Cypher-запроса для Neo4j
#с помощью структуры EDGES и NODES собираем запрос (например на изменение имени студента)
def graph_query(table):
    parts = ["WITH __value AS e"]
    for left, a, rel, right, b in EDGES.get(table, []): #обновляем связи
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

#region
    # 1. Kafka → Neo4j. Регистрируем коннектор обновления графа.
    # neo4j-graph — наше имя коннектора в Kafka Connect.
    # Neo4jConnector — класс установленного Neo4j Sink Connector.
    # **queries — готовые Cypher-запросы для каждого топика.
    # topics — топики таблиц, из которых строятся узлы, связи и назначения.
    # neo4j.uri — адрес Neo4j по протоколу Bolt внутри Docker-сети.
    # neo4j.authentication.type = BASIC — вход по имени и паролю.
    # neo4j.authentication.basic.username — пользователь Neo4j.
    # neo4j.authentication.basic.password — пароль из конфигурации Neo4j.
    # transforms = graph — имя преобразования перед записью в граф.
    # transforms.graph.type = GraphEvent — наш Java-класс подготавливает
    # событие и добавляет актуальные назначения затронутых проведений.
#endregion

    register("neo4j-graph", "org.neo4j.connectors.kafka.sink.Neo4jConnector", **queries, **{
        "topics": ",".join(PREFIX+t for t in tables), "neo4j.uri": "bolt://neo4j:7687",
        "neo4j.authentication.type": "BASIC", "neo4j.authentication.basic.username": "neo4j",
        "neo4j.authentication.basic.password": "mysecretpassword", "transforms": "graph",
        "transforms.graph.type": "practice.graph.GraphEvent"})
    mongo = {"connection.uri":"mongodb://admin:secret@mongodb:27017/", "database":"university"}
    for name, tables, handler in [
            ("departments", ["department"], "com.mongodb.kafka.connect.sink.cdc.debezium.rdbms.postgres.PostgresHandler"),
            ("organization", "university institute department specialty department_specialty student_group student".split(), "practice.mongo.Organization")]:
#region
    # 2. Kafka → MongoDB. Регистрируем два экземпляра MongoDB Sink.
    # mongo-departments — коннектор плоской коллекции кафедр.
    # mongo-organization — коннектор вложенных документов университетов.
    # MongoSinkConnector — класс установленного MongoDB-коннектора.
    # **mongo — общие настройки подключения для обоих экземпляров:
    # connection.uri — адрес MongoDB, имя пользователя и пароль.
    # database = university — имя целевой базы MongoDB.
    # collection — целевая коллекция: departments или organization.
    # topics — исходные топики, нужные конкретной коллекции.
    # change.data.capture.handler — класс обработки событий Debezium:
    # PostgresHandler — готовый обработчик для коллекции departments.
    # Organization — наш обработчик, собирающий документ университета
    # из данных нескольких связанных таблиц.
#endregion
        register("mongo-"+name, "com.mongodb.kafka.connect.MongoSinkConnector", **mongo, **{
            "collection":name, "topics":",".join(PREFIX+t for t in tables), "change.data.capture.handler":handler})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("lab", choices=["4", "5"])
    (lab4 if parser.parse_args().lab == "4" else lab5)()
