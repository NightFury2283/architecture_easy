# Итоговая архитектура ЛР4–5 и показ на защите

[Исходник PlantUML](01_cdc_architecture.puml) · [SVG для увеличения](01_cdc_architecture.svg) · [PNG](01_cdc_architecture.png)

![Итоговая архитектура](01_cdc_architecture.png)

## Как читать схему

От генератора до четырёх целевых СУБД идёт поток наполнения и изменений. Пользователь через Swagger и Gateway вызывает отчёты, которые читают получившиеся данные. Синие стрелки показывают загрузку, события и вызовы API. Зелёный пунктир обозначает запрос чтения, результат возвращается вызвавшему компоненту. Серые точки обозначают работу инфраструктуры.

Два блока Kafka Connect показывают source- и sink-роли одного контейнера. В нём зарегистрированы шесть коннекторов, один источник и пять приёмников. В MongoDB работают два экземпляра одного типа коннектора с разными обработчиками.

| Блок | Назначение |
|---|---|
| Генератор | Создаёт согласованный набор данных и с параметром `--only pg` записывает его в PostgreSQL. |
| PostgreSQL | Хранит исходные таблицы, расписание и журнал явок. Публикация `pub` и слот `practice_slot` позволяют получать изменения WAL. |
| Debezium Source | При первом запуске делает снимок, затем читает зафиксированные изменения PostgreSQL и публикует события. |
| Kafka Broker | Хранит события в топиках и выдаёт их независимым потребителям. У каждой логической таблицы свой топик `practice.public.<таблица>`. |
| Schema Registry | Хранит схемы ключей и значений Avro. Конвертеры Kafka Connect используют их при записи и чтении сообщений. Сами схемы сохраняются в служебном топике Kafka `_schemas`. |
| ZooKeeper | Обеспечивает координацию брокера в выбранном режиме Kafka. |
| Kafka UI | Показывает топики, сообщения и состояния коннекторов. Обращается к брокеру, Schema Registry и REST API Kafka Connect. |
| Elasticsearch Sink | Читает все 13 прикладных таблиц, формирует ID документа через DocumentKey, извлекает строку из события через unwrap и записывает документ. |
| Redis Sink | Читает student. StudentCards расширяет Stream Reactor, его HashTask записывает карточки в Redis Hash. |
| Neo4j Sink | Создаёт и меняет узлы и связи через Cypher. GraphEvent дочитывает назначения из PostgreSQL для затронутых проведений. |
| MongoDB Sink | PostgresHandler обновляет плоскую коллекцию кафедр. Organization расширяет CdcHandler и обновляет вложенный документ университета. |
| Gateway | Проверяет JWT пользователя и вызывает сервис нужной лабораторной с сервисным JWT. |
| Сервисы ЛР1–3 | Выполняют аналитические запросы и возвращают JSON через Gateway в Swagger. |

## Пример изменения фамилии

1. Выполняем UPDATE student в PostgreSQL. После COMMIT изменение становится доступно Debezium через WAL и pgoutput.
2. Debezium публикует событие в practice.public.student. Ключ содержит UUID студента, значение содержит before, after, source и op=u. Событие сериализуется в Avro.
3. Kafka хранит сообщение. Каждый sink обрабатывает его со своей позицией чтения. Приёмники могут завершить обработку в разное время.
4. Elasticsearch Sink использует UUID как ID документа. DocumentKey готовит строковый ключ, unwrap извлекает after. Документ получает новую фамилию.
5. Redis HashTask читает before и after, удаляет прежний ключ student:<номер> и записывает актуальные поля в одной MULTI/EXEC. При смене номера зачётки старый ключ тоже удаляется.
6. Neo4j Sink обновляет last_name узла Student. GraphEvent при необходимости подготавливает актуальные назначения.
7. MongoDB Organization получает событие, читает cdc.organization и возвращает операцию обновления документа вуза. ФИО внутри соответствующей группы меняется.

При INSERT операция c и заполнено after. При DELETE операция d и заполнено before, затем может прийти tombstone с пустым значением. У Elasticsearch настроено удаление по ключу, Redis использует номер зачётки из before. Снимок существующих строк имеет op=r.

## Пример изменения посещения

В PostgreSQL меняем attendance.is_present с false на true. Debezium отправляет событие в practice.public.attendance. GraphEvent извлекает schedule_id и читает из cdc.assignments актуальных слушателей, дату и явки этого проведения. Представление соединяет schedule, student, lecture, lecture_course, student_course и attendance.

Подготовленное значение получает Neo4j Sink. Cypher удаляет прежние рёбра затронутых проведений и записывает актуальные SCHEDULED. На нужном ребре is_present становится true. При следующем GET ЛР3 число посещённых часов соответствующего курса увеличивается на 2, план сохраняется. Курс должен удовлетворять условию специальной дисциплины кафедры группы.

При удалении отметки назначение сохраняется с is_present=false. При удалении проведения исчезают его назначения.

## Пример изменения кафедры

UPDATE department даёт событие в practice.public.department. mongo-departments применяет штатный PostgresHandler и обновляет отдельный документ кафедры. mongo-organization использует Organization, читает собранный JSON из cdc.organization и обновляет вложенную кафедру внутри документа вуза.

cdc.organization собирает студентов в группы, группы и специальности в кафедры, кафедры в институты, институты в университет. Обычное VIEW вычисляет результат по текущим таблицам при SELECT. Чтение выполняется Java-обработчиком после события Kafka.

## Пример GET отчёта

Пользователь авторизуется в Swagger, получает пользовательский JWT и вызывает GET отчёта. Gateway проверяет JWT, выпускает краткоживущий сервисный JWT и отправляет HTTP-запрос в сервис лабораторной. После проверки сервисного JWT начинается выборка.

| Отчёт | Порядок чтения |
|---|---|
| ЛР1 | Elasticsearch находит материалы по термину → Neo4j находит назначения за период → PostgreSQL дополняет справочники и считает рейтинг явок → Redis возвращает карточки выбранных студентов. |
| ЛР2 | Neo4j находит проведения с оборудованием и слушателей → PostgreSQL возвращает описания курсов, тем и групп. Python собирает отчёт и максимальную вместимость отдельного проведения. |
| ЛР3 | Neo4j выбирает группу и специальные курсы, считает назначения и явки → Redis возвращает карточки → MongoDB возвращает институт и вуз. |

JSON возвращается через Gateway. После SQL-изменения нужно дождаться доставки события перед проверкой обновлённого отчёта.

## Подготовка к показу

Выполнить в PowerShell. Данные и конфигурации уже подготовленного стенда сохраняются на томах.

```powershell
cd C:\Users\Aleksandr\Desktop\subjects\Architecture\practice01-databases
$env:COMPOSE_FILE = 'cdc/compose.yaml'
$env:COMPOSE_ENV_FILES = 'labs/.env'
docker compose --profile reports up -d
docker compose ps
function sql($query) {
    docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U admin -d practice_db -c $query
}
```

Для первого развёртывания на пустых томах используйте [инструкцию CDC](../../../cdc/README.md). Генератор очищает таблицы перед вставкой, поэтому перед защитой заполненного стенда достаточно up -d.

Открыть SVG-схему, [Kafka UI](http://localhost:18080), [Swagger](http://localhost:18000/docs) и [Neo4j Browser](http://localhost:17474). В Neo4j подключиться к bolt://localhost:17687, пользователь neo4j, пароль mysecretpassword. Для MongoDB открыть отдельную вкладку терминала.

## Последовательность защиты

1. Показать схему и провести указателем по пути «генератор → PostgreSQL → Debezium → Kafka → Sink → четыре СУБД». Объяснить, что генератор в этом режиме пишет только в PostgreSQL.
2. Показать пунктирные обращения Sink к PostgreSQL. Объяснить сборку персональных назначений и вложенного документа через представления.
3. Показать Schema Registry, ZooKeeper и Kafka UI. Коротко назвать назначение каждого по таблице выше.
4. В Kafka UI открыть Kafka Connect. Проверить RUNNING у коннекторов и задач. Затем открыть Topics и practice.public.student → Messages. Исходные строки снимка имеют op=r.
5. Продемонстрировать создание, изменение и удаление студента по командам ниже. После каждой операции показать событие и результаты в целевых хранилищах.
6. Продемонстрировать изменение кафедры в обеих коллекциях MongoDB. Это показывает штатный и собственный CDC-обработчики.
7. Перейти на схеме к Swagger → Gateway → сервисам отчётов. Выполнить один GET, показать данные и массив steps в Response body.
8. При запросе деталей открыть register.py и соответствующий Java-класс. Для повторной автоматической проверки выполнить python cdc/verify.py.

## Демонстрация студента

Создать уникального тестового студента и скопировать возвращённый UUID. Если CDC-DEMO уже использован, выбрать другой номер во всех следующих командах.

```powershell
sql "INSERT INTO student(group_id,department_id,first_name,last_name,student_card_number) SELECT id,department_id,'Иван','Тестов','CDC-DEMO' FROM student_group ORDER BY id LIMIT 1 RETURNING id;"
```

| Где смотреть | Действие |
|---|---|
| Kafka UI | В practice.public.student найти CDC-DEMO. После вставки op=c, after.last_name=Тестов. |
| Elasticsearch | Открыть http://localhost:19200/practice.public.student/_doc/UUID_СТУДЕНТА. При обновлении использовать тот же UUID. |
| Redis | Выполнить docker compose exec redis redis-cli --no-auth-warning -a mypassword HGETALL student:CDC-DEMO. |
| Neo4j | Выполнить запрос ниже, показать фамилию и связь с группой. |
| MongoDB | Выполнить запрос ниже, показать студента внутри вуза. |

```cypher
MATCH (s:Student {student_card_number:'CDC-DEMO'})-[:MEMBER_OF]->(g:StudentGroup)
RETURN s, g;
```

Открыть mongosh в отдельной вкладке PowerShell с теми же переменными Compose.

```powershell
docker compose exec mongodb mongosh -u admin -p secret --authenticationDatabase admin university
```

Следующий код выполняется внутри mongosh.

```javascript
db.organization.aggregate([
  {$unwind: "$institutes"},
  {$unwind: "$institutes.departments"},
  {$unwind: "$institutes.departments.groups"},
  {$unwind: "$institutes.departments.groups.students"},
  {$replaceWith: "$institutes.departments.groups.students"},
  {$match: {student_card_number: "CDC-DEMO"}}
])
```

Поменять фамилию и повторить чтение в каждом хранилище. В Kafka показать op=u, before.last_name=Тестов, after.last_name=Проверен.

```powershell
sql "UPDATE student SET last_name='Проверен' WHERE student_card_number='CDC-DEMO';"
```

Удалить студента и повторить проверки. В Kafka показать op=d. Elasticsearch возвращает found=false и HTTP 404. Redis EXISTS возвращает 0. Neo4j и MongoDB возвращают пустую выборку.

```powershell
sql "DELETE FROM student WHERE student_card_number='CDC-DEMO';"
docker compose exec redis redis-cli --no-auth-warning -a mypassword EXISTS student:CDC-DEMO
```

## Демонстрация вложенной кафедры

Создать кафедру и скопировать UUID.

```powershell
sql "INSERT INTO department(institute_id,name) SELECT id,'Кафедра CDC DEMO' FROM institute ORDER BY id LIMIT 1 RETURNING id;"
```

В mongosh проверить оба результата. UUID подставить в оба запроса и использовать тот же при изменении и удалении.

```javascript
db.departments.find({name: {$in: ["Кафедра CDC DEMO", "Кафедра CDC UPDATED"]}})
db.organization.aggregate([
  {$unwind: "$institutes"},
  {$unwind: "$institutes.departments"},
  {$replaceWith: "$institutes.departments"},
  {$match: {_id: "UUID_КАФЕДРЫ"}}
])
```

Переименовать кафедру, повторить оба запроса, затем удалить её и убедиться в исчезновении из обоих результатов. События смотреть в practice.public.department.

```powershell
sql "UPDATE department SET name='Кафедра CDC UPDATED' WHERE id='UUID_КАФЕДРЫ';"
# Показать результаты перед удалением.
sql "DELETE FROM department WHERE id='UUID_КАФЕДРЫ';"
```

## Показ готового отчёта

Авторизоваться в Swagger учётными данными из labs/.env. Вызвать GET /api/v1/labs/lab3/group-hours-report с group_name=БСБО-01-23. В ответе показать сведения о группе и вузе, карточки студентов, плановые и посещённые часы по курсам. В steps увидеть Neo4j → Redis → MongoDB.

Для ЛР1 использовать term=Базы данных, period_start=2025-09-08, period_end=2025-12-31, limit=10. Для ЛР2 использовать semester=5, enrollment_year=2023.

## Какие файлы открыть при вопросах по схеме

| Вопрос преподавателя | Файл |
|---|---|
| Где запускаются компоненты | cdc/compose.yaml |
| Как настроены публикация и WAL | cdc/postgres/02_cdc.sql и cdc/postgres/cdc.conf |
| Где source и sink получают настройки | cdc/register.py, функции lab4() и lab5() |
| Как задан ID Elasticsearch | cdc/connect/src/DocumentKey.java |
| Как записываются Hash-карточки Redis | cdc/connect/src/StudentCards.java |
| Как находятся слушатели и формируются связи | cdc/connect/src/GraphEvent.java, graph_query() в register.py |
| Как собирается вложенная организация | cdc/postgres/03_views.sql и cdc/connect/src/Organization.java |
| Как проверяется весь путь | cdc/verify.py |
