# Лабораторные работы 4 и 5

Выполняйте команды в PowerShell из папки `practice01-databases`. Проект Compose называется `practice-cdc`. У него отдельные тома и порты. Для Swagger используются существующие `labs/.env` и RSA-ключи ЛР1–3. На новой машине подготовьте их командами `python -m pip install cryptography` и `python scripts/prepare_local.py`.

## ЛР4. Первый запуск

```powershell
$env:COMPOSE_FILE = 'cdc/compose.yaml'
$env:COMPOSE_ENV_FILES = 'labs/.env'
docker compose up -d --build postgres broker schema-registry kafka-connect kafka-ui redis elasticsearch
docker compose exec postgres psql -U admin -d practice_db -c "SHOW wal_level" -c "TABLE pg_publication"
docker compose exec postgres psql -U admin -d practice_db -c "SELECT * FROM pg_create_logical_replication_slot('verify_wal2json','wal2json',true)"
docker compose exec postgres psql -U admin -d practice_db -c "SELECT count(*) FROM student"
```

При первом запуске в пустую базу загрузите данные. **Генератор очищает таблицы перед вставкой**. Если база уже заполнена, пропустите следующую команду.

```powershell
docker compose run --rm generator --only pg
```

Дождитесь ответа REST API и зарегистрируйте конфигурации.

```powershell
Invoke-RestMethod http://localhost:18083/connector-plugins | Select-Object class
python cdc/register.py 4
Invoke-RestMethod 'http://localhost:18083/connectors?expand=status' | ConvertTo-Json -Depth 10
```

В [Kafka UI](http://localhost:18080) откройте Topics → practice.public.student → Messages. Старые строки приходят с `op=r`. В PostgreSQL после `COMMIT` вставка, изменение и удаление дают соответственно `c`, `u`, `d`. Временный слот выше проверяет наличие wal2json и закрывается вместе с сеансом. Рабочий слот `practice_slot` использует pgoutput и публикацию pub. Schema Registry хранит схемы Avro.

## ЛР5. Подключение графа и документов

Если том PostgreSQL впервые создан на отдельном коммите ЛР4, один раз выполните `Get-Content -Raw -Encoding utf8 cdc/postgres/03_views.sql | docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U admin -d practice_db`. При первом запуске из финальной версии Compose выполняет этот SQL автоматически.

```powershell
docker compose up -d neo4j mongodb
foreach ($label in 'Student','Lecture','Course','StudentGroup','Department','Specialty') {
  docker compose exec -T neo4j cypher-shell -u neo4j -p mysecretpassword "CREATE CONSTRAINT IF NOT EXISTS FOR (n:$label) REQUIRE n.pg_id IS UNIQUE"
}
docker compose exec neo4j cypher-shell -u neo4j -p mysecretpassword 'CREATE INDEX IF NOT EXISTS FOR ()-[r:SCHEDULED]-() ON (r.schedule_id)'
python cdc/register.py 5
docker compose --profile reports up -d --build api-gateway
```

Откройте Kafka UI → Kafka Connect. У каждого коннектора и его задачи должен быть статус RUNNING. Дождитесь обработки снимка. Наличие статуса RUNNING само по себе ещё не означает, что все строки уже доставлены.

## Одна демонстрация для четырёх хранилищ

Создайте тестового студента в существующей группе. Сверяйте результат после **каждой** команды изменения, пока новая запись или значение не появятся во всех четырёх системах.

```powershell
function sql($query) { docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U admin -d practice_db -c $query }
sql "INSERT INTO student(group_id,department_id,first_name,last_name,student_card_number) SELECT id,department_id,'Иван','Тестов','CDC-DEMO' FROM student_group ORDER BY id LIMIT 1"
```

| Где проверить | Команда или действие |
|---|---|
| Kafka | В топике `practice.public.student` открыть последнее событие, скопировать `id`. |
| Elasticsearch | Открыть `http://localhost:19200/practice.public.student/_doc/<id>`. В документе проверить `last_name`. |
| Redis | `docker compose exec redis redis-cli -a mypassword HGETALL student:CDC-DEMO` |
| Neo4j | В [Neo4j Browser](http://localhost:17474) подключиться к `bolt://localhost:17687`, пользователь `neo4j`, пароль `mysecretpassword`. Выполнить `MATCH (s:Student {student_card_number:'CDC-DEMO'})-[:MEMBER_OF]->(g) RETURN s,g`. |
| MongoDB | Открыть `docker compose exec mongodb mongosh -u admin -p secret --authenticationDatabase admin university`. Выполнить `db.organization.aggregate([{$unwind:"$institutes"},{$unwind:"$institutes.departments"},{$unwind:"$institutes.departments.groups"},{$unwind:"$institutes.departments.groups.students"},{$replaceWith:"$institutes.departments.groups.students"},{$match:{student_card_number:"CDC-DEMO"}}])`. |

```powershell
sql "UPDATE student SET last_name='Проверен' WHERE student_card_number='CDC-DEMO'"
# Повторите проверки. Затем удалите запись.
sql "DELETE FROM student WHERE student_card_number='CDC-DEMO'"
```

После удаления Elasticsearch возвращает `found:false`, Redis `EXISTS student:CDC-DEMO` возвращает 0, графовый и документный запросы возвращают пустую выборку. Для отдельной демонстрации штатного MongoDB PostgresHandler создайте кафедру, переименуйте её и удалите. Смотрите `db.departments.find()` и вложенный список кафедр `db.organization.findOne().institutes`.

## Что объяснить на защите

- Генератор пишет только в PostgreSQL. Debezium сначала считывает таблицы, затем получает изменения WAL. У каждой логической таблицы свой топик. Партиции посещений публикуются от имени attendance.
- Elasticsearch получает все 13 таблиц. Ключ Kafka задаёт ID документа, поэтому обновление заменяет прежнюю версию. Удаление доставляется по тому же ключу. Имя lecture_materials для ЛР1 — alias индекса материалов.
- Redis читает только student. Класс StudentCards расширяет коннектор Stream Reactor, а его задача записывает Hash, который читают ЛР1 и ЛР3. Поле before даёт прежний номер зачётки для удаления и переименования ключа.
- Neo4j Sink исполняет Cypher для каждой таблицы. Для персональных назначений преобразование GraphEvent по событию читает актуальный состав затронутых проведений из SQL-представления cdc.assignments. Учитываются группа и запись на электив. Дата и явка находятся на ребре SCHEDULED. Удаление отметки оставляет назначение с is_present=false.
- MongoDB использует два экземпляра одного sink. PostgresHandler поддерживает плоскую коллекцию кафедр. Organization расширяет CdcHandler и при изменениях нескольких таблиц читает согласованный документ из представления cdc.organization. Для учебного набора с одним вузом пересборка документа также обрабатывает переносы между группами.
- Таким образом, для двух составных моделей есть дополнительные чтения PostgreSQL внутри коннекторов. Запись в целевые СУБД инициирует событие Kafka. Исходные события Debezium остаются доступны другим подписчикам.
- Для проверки прежних запросов открыть [Swagger](http://localhost:18000/docs), авторизоваться как в ЛР1–3. ЛР1 — «Базы данных», 08.09–31.12.2025, limit 10. ЛР2 — semester 5, enrollment_year 2023. ЛР3 — БСБО-01-23. Если изменить отметку посещения специальной лекции с false на true, план останется прежним, число посещённых часов у студента увеличится на два.

Для повторного запуска используйте `docker compose --profile reports up -d` с теми же переменными Compose. Kafka хранит позиции чтения на томах. Для остановки — `docker compose --profile reports stop`. Для просмотра причины ошибки используйте статус конкретного коннектора по адресу `http://localhost:18083/connectors/<имя>/status` и `docker compose logs --tail 100 kafka-connect`.

Автоматическая проверка после обработки снимка — `python cdc/verify.py`. Скрипт проверяет состояния задач, создаёт своего тестового студента, сверяет четыре хранилища после каждой операции и вызывает три отчёта через Gateway.
