# Лабораторная №1: отчёт о тестировании выборки

Прогон 2026-10-31, seed 42, порядок по разделу 3.7 ТЗ.

## 1. docker ps

```
practice01-gateway         Up 6 seconds              0.0.0.0:8000->8000/tcp
practice01-lab1            Up 6 seconds              8001/tcp
practice01-postgres        Up 5 minutes (healthy)    0.0.0.0:5432->5432/tcp
practice01-redis           Up 14 minutes (healthy)   0.0.0.0:6379->6379/tcp
practice01-mongodb         Up 14 minutes (healthy)   0.0.0.0:27017->27017/tcp
practice01-elasticsearch   Up 14 minutes (healthy)   0.0.0.0:9200->9200/tcp, 0.0.0.0:9300->9300/tcp
practice01-neo4j           Up 14 minutes (healthy)   0.0.0.0:7474->7474/tcp, 7473/tcp, 0.0.0.0:7687->7687/tcp
```

## 2. Счётчики хранилищ до генерации

```
--- PostgreSQL
 students | groups | lectures | materials | schedules | attendance | electives
----------+--------+----------+-----------+-----------+------------+-----------
        0 |      0 |        0 |         0 |         0 |          0 |         0
(1 row)

--- Redis: ключей student:*
0
--- Redis: всего ключей (кроме студентов быть не должно)
0
--- MongoDB
{
  organization: 0,
  materials: 0,
  groups_in_doc: 0
}
--- Neo4j
rel, cnt
NULL, 0
attended_rels
0
--- Elasticsearch
index docs.count
```

## 2. Счётчики хранилищ после генерации

```
--- PostgreSQL
 students | groups | lectures | materials | schedules | attendance | electives
----------+--------+----------+-----------+-----------+------------+-----------
     1200 |     40 |       48 |        48 |      1920 |      50580 |       615
(1 row)

--- Redis: ключей student:*
1200
--- Redis: всего ключей (кроме студентов быть не должно)
1200
--- MongoDB
{
  organization: 1,
  materials: 48,
  groups_in_doc: 40
}
--- Neo4j
label, cnt
"Course", 4
"Department", 3
"Lecture", 48
"Schedule", 1920
"Specialty", 1
"Student", 1200
"StudentGroup", 40
rel, cnt
"BELONGS_TO", 1240
"ELECTED", 615
"FOR_LECTURE", 1920
"HAS_COURSE", 4
"HAS_LECTURE", 48
"HAS_SCHEDULE", 1920
"HAS_SPECIALTY", 1
"MEMBER_OF", 1200
"STUDIES", 40
attended_rels
0
--- Elasticsearch
index             docs.count
courses                    4
lecture_materials         48
specialties                1
```

## 3. Партиции attendance, аудит, согласованность кафедр

```
   partition    | count
----------------+-------
 attendance_w1  |  1200
 attendance_w2  |  2400
 attendance_w3  |  3600
 attendance_w4  |  3015
 attendance_w5  |  3015
 attendance_w6  |  3015
 attendance_w7  |  2400
 attendance_w8  |  3015
 attendance_w9  |  3015
 attendance_w10 |  2400
 attendance_w11 |  3015
 attendance_w12 |  3015
 attendance_w13 |  2400
 attendance_w14 |  3015
 attendance_w15 |  3015
 attendance_w16 |  2400
 attendance_w17 |  3015
 attendance_w18 |  1815
 attendance_w19 |  1200
 attendance_w20 |   615
(20 rows)

 created_by
------------
 app_loader
(1 row)

 bad_group_dep
---------------
             0
(1 row)

 bad_student_dep
-----------------
               0
(1 row)

```

## 4–6. Аутентификация, основной запрос, сценарии

```
=== 4. Аутентификация
  неверный пароль: 401
  login: token_type = bearer access_token = eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ…

=== без токена: HTTP 401
{"detail": "Not authenticated"}

=== неверный токен: HTTP 401
{"detail": "Невалидный JWT"}

=== просроченный токен: HTTP 401
{"detail": "Срок действия JWT истёк"}

=== 5. Основной запрос term='Базы данных' 2025-09-08..2025-12-31: HTTP 200
  шаг 1. Elasticsearch | match_phrase по lecture_materials.content_text | занятий с термином: 12
  шаг 2. PostgreSQL    | lecture -> lecture_course -> student_group -> specialty, department | лекций: 9, курсов: 1, групп: 40
  шаг 3. MongoDB       | organization: кафедра -> институт -> университет | кафедр найдено: 1
  шаг 4. Neo4j         | StudentGroup -> Schedule -> Lecture <- Course за период, студенты групп | групп: 40, занятий: 320, студентов: 1200
  шаг 5. PostgreSQL    | attendance по schedule_id, партиции по week_start_date | отобрано студентов: 10, процент: 0.0% … 12.5%
  шаг 6. Redis         | HGETALL student:{зачётка} одним pipeline | попаданий: 10, промахов (дочитано из PG): 0
  matched_lectures=9 matched_courses=[('Базы данных', 9)]
     0.0%  0/8  23Б1427  Анисимов Василий Фёдорович  БСБО-15-23
     0.0%  0/8  23Б1987  Щербакова Елизавета Натановна  БСБО-33-23
     0.0%  0/8  23Б1775  Лукина Регина Кузьминична  БСБО-26-23
     0.0%  0/8  23Б2053  Крюкова Октябрина Александровна  БСБО-36-23
     0.0%  0/8  23Б1142  Николаева Олимпиада Робертовна  БСБО-05-23
     0.0%  0/8  23Б1345  Фадеев Ерофей Денисович  БСБО-12-23
     0.0%  0/8  23Б2040  Молчанов Ратмир Георгиевич  БСБО-35-23
     0.0%  0/8  23Б2167  Петухова Элеонора Афанасьевна  БСБО-39-23
    12.5%  1/8  23Б1518  Фокина Алина Рубеновна  БСБО-18-23
    12.5%  1/8  23Б1452  Авдеев Елисей Гертрудович  БСБО-16-23
  пример строки: {
  "student_id": "2e4bebc4-2989-4880-a77d-1be96070b6a1",
  "student_card_number": "23Б1427",
  "last_name": "Анисимов",
  "first_name": "Василий",
  "patronymic": "Фёдорович",
  "email": "andreevvjacheslav@example.com",
  "enrollment_date": "2023-09-01",
  "group_name": "БСБО-15-23",
  "specialty_name": "Информационные системы и технологии",
  "specialty_code": "09.03.02",
  "degree_level": "Бакалавриат",
  "department_name": "Кафедра КБ-3 «Разработка программных решений»",
  "institute_name": "Институт кибербезопасности и цифровых технологий",
  "university_name": "РТУ МИРЭА",
  "planned_lectures": 8,
  "attended_lectures": 0,
  "attendance_percent": 0.0
}

=== 6а. Фраза из нескольких слов 'Курс Базы данных': HTTP 200
  шаг 1. Elasticsearch | match_phrase по lecture_materials.content_text | занятий с термином: 12
  шаг 2. PostgreSQL    | lecture -> lecture_course -> student_group -> specialty, department | лекций: 9, курсов: 1, групп: 40
  шаг 3. MongoDB       | organization: кафедра -> институт -> университет | кафедр найдено: 1
  шаг 4. Neo4j         | StudentGroup -> Schedule -> Lecture <- Course за период, студенты групп | групп: 40, занятий: 320, студентов: 1200
  шаг 5. PostgreSQL    | attendance по schedule_id, партиции по week_start_date | отобрано студентов: 10, процент: 0.0% … 12.5%
  шаг 6. Redis         | HGETALL student:{зачётка} одним pipeline | попаданий: 10, промахов (дочитано из PG): 0
  matched_lectures=9 matched_courses=[('Базы данных', 9)]
     0.0%  0/8  23Б1427  Анисимов Василий Фёдорович  БСБО-15-23
     0.0%  0/8  23Б1987  Щербакова Елизавета Натановна  БСБО-33-23
     0.0%  0/8  23Б1775  Лукина Регина Кузьминична  БСБО-26-23
     0.0%  0/8  23Б2053  Крюкова Октябрина Александровна  БСБО-36-23
     0.0%  0/8  23Б1142  Николаева Олимпиада Робертовна  БСБО-05-23
     0.0%  0/8  23Б1345  Фадеев Ерофей Денисович  БСБО-12-23
     0.0%  0/8  23Б2040  Молчанов Ратмир Георгиевич  БСБО-35-23
     0.0%  0/8  23Б2167  Петухова Элеонора Афанасьевна  БСБО-39-23
    12.5%  1/8  23Б1518  Фокина Алина Рубеновна  БСБО-18-23
    12.5%  1/8  23Б1452  Авдеев Елисей Гертрудович  БСБО-16-23

=== 6б. Морфология 'базам данных': HTTP 200
  шаг 1. Elasticsearch | match_phrase по lecture_materials.content_text | занятий с термином: 12
  шаг 2. PostgreSQL    | lecture -> lecture_course -> student_group -> specialty, department | лекций: 9, курсов: 1, групп: 40
  шаг 3. MongoDB       | organization: кафедра -> институт -> университет | кафедр найдено: 1
  шаг 4. Neo4j         | StudentGroup -> Schedule -> Lecture <- Course за период, студенты групп | групп: 40, занятий: 320, студентов: 1200
  шаг 5. PostgreSQL    | attendance по schedule_id, партиции по week_start_date | отобрано студентов: 10, процент: 0.0% … 12.5%
  шаг 6. Redis         | HGETALL student:{зачётка} одним pipeline | попаданий: 10, промахов (дочитано из PG): 0
  matched_lectures=9 matched_courses=[('Базы данных', 9)]
     0.0%  0/8  23Б1427  Анисимов Василий Фёдорович  БСБО-15-23
     0.0%  0/8  23Б1987  Щербакова Елизавета Натановна  БСБО-33-23
     0.0%  0/8  23Б1775  Лукина Регина Кузьминична  БСБО-26-23
     0.0%  0/8  23Б2053  Крюкова Октябрина Александровна  БСБО-36-23
     0.0%  0/8  23Б1142  Николаева Олимпиада Робертовна  БСБО-05-23
     0.0%  0/8  23Б1345  Фадеев Ерофей Денисович  БСБО-12-23
     0.0%  0/8  23Б2040  Молчанов Ратмир Георгиевич  БСБО-35-23
     0.0%  0/8  23Б2167  Петухова Элеонора Афанасьевна  БСБО-39-23
    12.5%  1/8  23Б1518  Фокина Алина Рубеновна  БСБО-18-23
    12.5%  1/8  23Б1452  Авдеев Елисей Гертрудович  БСБО-16-23

=== 6в. Узкий период 2025-09-08..2025-09-21, term='Архитектура': HTTP 200
  шаг 1. Elasticsearch | match_phrase по lecture_materials.content_text | занятий с термином: 15
  шаг 2. PostgreSQL    | lecture -> lecture_course -> student_group -> specialty, department | лекций: 12, курсов: 4, групп: 40
  шаг 3. MongoDB       | organization: кафедра -> институт -> университет | кафедр найдено: 1
  шаг 4. Neo4j         | StudentGroup -> Schedule -> Lecture <- Course за период, студенты групп | групп: 40, занятий: 80, студентов: 1200
  шаг 5. PostgreSQL    | attendance по schedule_id, партиции по week_start_date | отобрано студентов: 10, процент: 0.0% … 0.0%
  шаг 6. Redis         | HGETALL student:{зачётка} одним pipeline | попаданий: 10, промахов (дочитано из PG): 0
  matched_lectures=12 matched_courses=[('Архитектура бизнеса в высокотехнологичных отраслях', 9), ('Базы данных', 1), ('Машинное обучение', 1), ('Разработка мобильных приложений', 1)]
     0.0%  0/2  23Б1240  Никонов Дмитрий Владленович  БСБО-09-23
     0.0%  0/2  23Б2081  Ефимова Нонна Богдановна  БСБО-37-23
     0.0%  0/2  23Б1731  Галкин Петр Федосеевич  БСБО-25-23
     0.0%  0/2  23Б2097  Трофимов Фома Феодосьевич  БСБО-37-23
     0.0%  0/2  23Б1229  Савельев Аркадий Бориславович  БСБО-08-23
     0.0%  0/2  23Б1521  Орехова Эмилия Юрьевна  БСБО-18-23
     0.0%  0/2  23Б1338  Герасимова Антонина Валентиновна  БСБО-12-23
     0.0%  0/2  23Б1089  Ефремов Владимир Адрианович  БСБО-03-23
     0.0%  0/2  23Б1540  Филиппова Элеонора Юрьевна  БСБО-19-23
     0.0%  0/2  23Б2186  Уварова Ольга Валентиновна  БСБО-40-23

=== 6г. Курс по выбору 'Машинное обучение', limit=5: HTTP 200
  шаг 1. Elasticsearch | match_phrase по lecture_materials.content_text | занятий с термином: 12
  шаг 2. PostgreSQL    | lecture -> lecture_course -> student_group -> specialty, department | лекций: 9, курсов: 1, групп: 40
  шаг 3. MongoDB       | organization: кафедра -> институт -> университет | кафедр найдено: 1
  шаг 4. Neo4j         | StudentGroup -> Schedule -> Lecture <- Course за период, студенты групп | групп: 40, занятий: 280, студентов: 615
  шаг 5. PostgreSQL    | attendance по schedule_id, партиции по week_start_date | отобрано студентов: 5, процент: 0.0% … 0.0%
  шаг 6. Redis         | HGETALL student:{зачётка} одним pipeline | попаданий: 5, промахов (дочитано из PG): 0
  matched_lectures=9 matched_courses=[('Машинное обучение', 9)]
     0.0%  0/7  23Б1452  Авдеев Елисей Гертрудович  БСБО-16-23
     0.0%  0/7  23Б1531  Дьячков Евгений Эдгарович  БСБО-18-23
     0.0%  0/7  23Б1534  Лебедева Анастасия Вениаминовна  БСБО-18-23
     0.0%  0/7  23Б1177  Доронина Виктория Николаевна  БСБО-06-23
     0.0%  0/7  23Б1711  Полякова Алина Рудольфовна  БСБО-24-23

=== 6д. Термин не найден 'квазар': HTTP 200
  шаг 1. Elasticsearch | match_phrase по lecture_materials.content_text | занятий с термином: 0
  matched_lectures=0 matched_courses=[]

=== 6е. period_start > period_end: HTTP 400
{"detail": "period_start не может быть позже period_end"}

=== 6ж. term из 1 символа: HTTP 422
{"detail": [{"type": "string_too_short", "loc": ["query", "term"], "msg": "String should have at least 2 characters", "input": "Б", "ctx": {"min_length": 2}}]}

=== 6з. limit=0: HTTP 422
{"detail": [{"type": "greater_than_equal", "loc": ["query", "limit"], "msg": "Input should be greater than or equal to 1", "input": "0", "ctx": {"ge": 1}}]}
```

## 7–8. Ручная сверка SQL, partition pruning, права app_lab

```
=== 7. Ручная сверка для 23Б1518 (в отчёте 1/8 = 12.5%)
 student_card_number | last_name | planned | attended | percent
---------------------+-----------+---------+----------+---------
 23Б1427             | Анисимов  |       8 |        0 |    0.00
 23Б1518             | Фокина    |       8 |        1 |   12.50
(2 rows)

=== 8. Partition pruning (две недели)
                                    QUERY PLAN
-----------------------------------------------------------------------------------
 HashAggregate (actual rows=1200 loops=1)
   Group Key: attendance.student_id
   Batches: 1  Memory Usage: 209kB
   ->  Append (actual rows=3600 loops=1)
         ->  Seq Scan on attendance_w1 attendance_1 (actual rows=1200 loops=1)
               Filter: (week_start_date = ANY ('{2025-09-08,2025-09-15}'::date[]))
         ->  Seq Scan on attendance_w2 attendance_2 (actual rows=2400 loops=1)
               Filter: (week_start_date = ANY ('{2025-09-08,2025-09-15}'::date[]))
(8 rows)

=== app_lab не может писать
ERROR:  permission denied for table attendance
```

## 9. Redis (промах и TTL), цепочка Neo4j, одинаковые UUID

```
=== 9. Redis: TTL до удаления (-1 = без срока)
-1
DEL:
1
повторный запрос:
  шаг Redis: попаданий: 9, промахов (дочитано из PG): 1 | первый в отчёте: 23Б1427 Анисимов
TTL после дочитки из PG:
86400
профиль:
id	2e4bebc4-2989-4880-a77d-1be96070b6a1
student_card_number	23Б1427
first_name	Василий
last_name	Анисимов
patronymic	Фёдорович
email	andreevvjacheslav@example.com
enrollment_date	2023-09-01
group_id	ff4625af-bd20-463b-b275-b5f3d436a7a8
department_id	17fc695a-07a0-4a6e-8822-e8f36c031199
ещё раз (теперь попадание):
  шаг Redis: попаданий: 10, промахов (дочитано из PG): 0 | первый в отчёте: 23Б1427 Анисимов
=== Neo4j: цепочка преподавателя
st.last_name, g.name, sc.date, l.title, c.name, c.is_elective
"Исаев", "БСБО-16-23", 2025-09-09, "Архитектура бизнеса в высокотехнологичных отраслях: Введение", "Архитектура бизнеса в высокотехнологичных отраслях", FALSE
"Владимирова", "БСБО-16-23", 2025-09-09, "Архитектура бизнеса в высокотехнологичных отраслях: Введение", "Архитектура бизнеса в высокотехнологичных отраслях", FALSE
"Богданова", "БСБО-16-23", 2025-09-09, "Архитектура бизнеса в высокотехнологичных отраслях: Введение", "Архитектура бизнеса в высокотехнологичных отраслях", FALSE
=== Одинаковые UUID во всех хранилищах (студент 23Б1427)
PG:    2e4bebc4-2989-4880-a77d-1be96070b6a1
Redis: 2e4bebc4-2989-4880-a77d-1be96070b6a1
Mongo: 2e4bebc4-2989-4880-a77d-1be96070b6a1
Neo4j: "2e4bebc4-2989-4880-a77d-1be96070b6a1"
```

## Ошибки 503 и повторный запуск генератора

```
=== 503: остановлен сервис лабы
  HTTP 503 {"detail":"Сервис лабораторной недоступен: [Errno -3] Temporary failure in name resolution"}
=== 503: остановлен MongoDB
  HTTP 503 {"detail":"Хранилище недоступно: mongodb:27017: [Errno 104] Connection reset by peer (configured timeouts: socketTimeoutMS: 20000.0ms, connectTimeoutMS: 20000.0
=== после восстановления MongoDB
  HTTP 200 {"term":"Базы данных","period_start":"2
=== Повторный запуск генератора
Сгенерировано записей: {'universities': 1, 'institutes': 1, 'departments': 3, 'specialties': 1, 'department_specialty': 1, 'groups': 40, 'students': 1200, 'lecture_courses': 4, 'student_courses': 615, 'lectures': 48, 'lecture_materials': 48, 'schedules': 1920, 'attendances': 50580}
UUID 23Б1427 после повтора: 2e4bebc4-2989-4880-a77d-1be96070b6a1
1200
50580
```

## Полный JSON основного запроса

```json
{
  "term": "Базы данных",
  "period_start": "2025-09-08",
  "period_end": "2025-12-31",
  "matched_lectures": 9,
  "matched_courses": [
    {
      "course_name": "Базы данных",
      "semester": 5,
      "lectures_count": 9
    }
  ],
  "students": [
    {
      "student_id": "2e4bebc4-2989-4880-a77d-1be96070b6a1",
      "student_card_number": "23Б1427",
      "last_name": "Анисимов",
      "first_name": "Василий",
      "patronymic": "Фёдорович",
      "email": "andreevvjacheslav@example.com",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-15-23",
      "specialty_name": "Информационные системы и технологии",
      "specialty_code": "09.03.02",
      "degree_level": "Бакалавриат",
      "department_name": "Кафедра КБ-3 «Разработка программных решений»",
      "institute_name": "Институт кибербезопасности и цифровых технологий",
      "university_name": "РТУ МИРЭА",
      "planned_lectures": 8,
      "attended_lectures": 0,
      "attendance_percent": 0.0
    },
    {
      "student_id": "34fadee1-0696-4d48-98d4-2238331de35c",
      "student_card_number": "23Б1987",
      "last_name": "Щербакова",
      "first_name": "Елизавета",
      "patronymic": "Натановна",
      "email": "kallistrat1978@example.com",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-33-23",
      "specialty_name": "Информационные системы и технологии",
      "specialty_code": "09.03.02",
      "degree_level": "Бакалавриат",
      "department_name": "Кафедра КБ-3 «Разработка программных решений»",
      "institute_name": "Институт кибербезопасности и цифровых технологий",
      "university_name": "РТУ МИРЭА",
      "planned_lectures": 8,
      "attended_lectures": 0,
      "attendance_percent": 0.0
    },
    {
      "student_id": "503b4078-a39c-4ec6-b746-4c02871854c1",
      "student_card_number": "23Б1775",
      "last_name": "Лукина",
      "first_name": "Регина",
      "patronymic": "Кузьминична",
      "email": "ladimir1984@example.net",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-26-23",
      "specialty_name": "Информационные системы и технологии",
      "specialty_code": "09.03.02",
      "degree_level": "Бакалавриат",
      "department_name": "Кафедра КБ-3 «Разработка программных решений»",
      "institute_name": "Институт кибербезопасности и цифровых технологий",
      "university_name": "РТУ МИРЭА",
      "planned_lectures": 8,
      "attended_lectures": 0,
      "attendance_percent": 0.0
    },
    {
      "student_id": "6772fe9f-999b-4859-8f5e-0f0bcd67b5df",
      "student_card_number": "23Б2053",
      "last_name": "Крюкова",
      "first_name": "Октябрина",
      "patronymic": "Александровна",
      "email": "blinovmarian@example.net",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-36-23",
      "specialty_name": "Информационные системы и технологии",
      "specialty_code": "09.03.02",
      "degree_level": "Бакалавриат",
      "department_name": "Кафедра КБ-3 «Разработка программных решений»",
      "institute_name": "Институт кибербезопасности и цифровых технологий",
      "university_name": "РТУ МИРЭА",
      "planned_lectures": 8,
      "attended_lectures": 0,
      "attendance_percent": 0.0
    },
    {
      "student_id": "7337c599-7984-4388-9c8a-ee30be6033f7",
      "student_card_number": "23Б1142",
      "last_name": "Николаева",
      "first_name": "Олимпиада",
      "patronymic": "Робертовна",
      "email": "galaktion_1991@example.net",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-05-23",
      "specialty_name": "Информационные системы и технологии",
      "specialty_code": "09.03.02",
      "degree_level": "Бакалавриат",
      "department_name": "Кафедра КБ-3 «Разработка программных решений»",
      "institute_name": "Институт кибербезопасности и цифровых технологий",
      "university_name": "РТУ МИРЭА",
      "planned_lectures": 8,
      "attended_lectures": 0,
      "attendance_percent": 0.0
    },
    {
      "student_id": "a79b44b6-da50-4fed-9d4a-3d81b3a7d0e0",
      "student_card_number": "23Б1345",
      "last_name": "Фадеев",
      "first_name": "Ерофей",
      "patronymic": "Денисович",
      "email": "nazarovprokofi@example.net",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-12-23",
      "specialty_name": "Информационные системы и технологии",
      "specialty_code": "09.03.02",
      "degree_level": "Бакалавриат",
      "department_name": "Кафедра КБ-3 «Разработка программных решений»",
      "institute_name": "Институт кибербезопасности и цифровых технологий",
      "university_name": "РТУ МИРЭА",
      "planned_lectures": 8,
      "attended_lectures": 0,
      "attendance_percent": 0.0
    },
    {
      "student_id": "aea4a441-c47f-457e-b796-611fc7c1fb1b",
      "student_card_number": "23Б2040",
      "last_name": "Молчанов",
      "first_name": "Ратмир",
      "patronymic": "Георгиевич",
      "email": "kasjan_35@example.org",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-35-23",
      "specialty_name": "Информационные системы и технологии",
      "specialty_code": "09.03.02",
      "degree_level": "Бакалавриат",
      "department_name": "Кафедра КБ-3 «Разработка программных решений»",
      "institute_name": "Институт кибербезопасности и цифровых технологий",
      "university_name": "РТУ МИРЭА",
      "planned_lectures": 8,
      "attended_lectures": 0,
      "attendance_percent": 0.0
    },
    {
      "student_id": "d7d3b9d9-4c85-4233-8325-bd9ebf98e734",
      "student_card_number": "23Б2167",
      "last_name": "Петухова",
      "first_name": "Элеонора",
      "patronymic": "Афанасьевна",
      "email": "xzikova@example.net",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-39-23",
      "specialty_name": "Информационные системы и технологии",
      "specialty_code": "09.03.02",
      "degree_level": "Бакалавриат",
      "department_name": "Кафедра КБ-3 «Разработка программных решений»",
      "institute_name": "Институт кибербезопасности и цифровых технологий",
      "university_name": "РТУ МИРЭА",
      "planned_lectures": 8,
      "attended_lectures": 0,
      "attendance_percent": 0.0
    },
    {
      "student_id": "0a8bb5b4-9049-4583-ac86-a890d7b00bdc",
      "student_card_number": "23Б1518",
      "last_name": "Фокина",
      "first_name": "Алина",
      "patronymic": "Рубеновна",
      "email": "romanovauljana@example.com",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-18-23",
      "specialty_name": "Информационные системы и технологии",
      "specialty_code": "09.03.02",
      "degree_level": "Бакалавриат",
      "department_name": "Кафедра КБ-3 «Разработка программных решений»",
      "institute_name": "Институт кибербезопасности и цифровых технологий",
      "university_name": "РТУ МИРЭА",
      "planned_lectures": 8,
      "attended_lectures": 1,
      "attendance_percent": 12.5
    },
    {
      "student_id": "10142131-7505-45f5-9f70-8368cb3cf8ca",
      "student_card_number": "23Б1452",
      "last_name": "Авдеев",
      "first_name": "Елисей",
      "patronymic": "Гертрудович",
      "email": "ermakovaljubov@example.net",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-16-23",
      "specialty_name": "Информационные системы и технологии",
      "specialty_code": "09.03.02",
      "degree_level": "Бакалавриат",
      "department_name": "Кафедра КБ-3 «Разработка программных решений»",
      "institute_name": "Институт кибербезопасности и цифровых технологий",
      "university_name": "РТУ МИРЭА",
      "planned_lectures": 8,
      "attended_lectures": 1,
      "attendance_percent": 12.5
    }
  ],
  "steps": [
    {
      "store": "Elasticsearch",
      "action": "match_phrase по lecture_materials.content_text",
      "result": "занятий с термином: 12"
    },
    {
      "store": "PostgreSQL",
      "action": "lecture -> lecture_course -> student_group -> specialty, department",
      "result": "лекций: 9, курсов: 1, групп: 40"
    },
    {
      "store": "MongoDB",
      "action": "organization: кафедра -> институт -> университет",
      "result": "кафедр найдено: 1"
    },
    {
      "store": "Neo4j",
      "action": "StudentGroup -> Schedule -> Lecture <- Course за период, студенты групп",
      "result": "групп: 40, занятий: 320, студентов: 1200"
    },
    {
      "store": "PostgreSQL",
      "action": "attendance по schedule_id, партиции по week_start_date",
      "result": "отобрано студентов: 10, процент: 0.0% … 12.5%"
    },
    {
      "store": "Redis",
      "action": "HGETALL student:{зачётка} одним pipeline",
      "result": "попаданий: 10, промахов (дочитано из PG): 0"
    }
  ]
}
```
