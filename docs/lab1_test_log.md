# Лабораторная работа 1 — фактический журнал проверки

Прогон: 2026-11-14T00:51:17+03:00. Датасет seed 42, 40 групп × 50 = 2000 студентов.

Проверки выполняются против запущенных контейнеров. Моки хранилищ не используются; SQL-эталон обходит реляционную модель без Neo4j и Redis.
Входные lecture_id для эталона получены из реального простого поиска ES; отдельно приведены тексты найденных материалов.

## Счётчики хранилищ и признак ЛР3

```json
{
  "postgres": {
    "students": 2000,
    "groups": 40,
    "lectures": 48,
    "materials": 48,
    "schedules": 1920,
    "attendance": 84156,
    "electives": 1013,
    "special_lectures": 27,
    "lab_role": "app_lab",
    "can_update": false
  },
  "redis_students": 2000,
  "mongo": {
    "organizations": 1,
    "groups": 40,
    "students": 2000,
    "materials": 48
  },
  "neo4j": {
    "Student": 2000,
    "Course": 4,
    "Lecture": 48,
    "Schedule": 1920,
    "Department": 3,
    "Specialty": 1,
    "StudentGroup": 40
  },
  "elasticsearch": {
    "lecture_materials": 48,
    "courses": 4,
    "specialties": 1
  },
  "versions": {
    "elasticsearch_server": "7.17.26",
    "elasticsearch_client": "8.19.3"
  }
}
```

## Аутентификация и валидация

| Проверка | HTTP | Результат |
|---|---:|---|
| login | 200 | PASS |
| wrong password | 401 | PASS |
| gateway without token | 401 | PASS |
| lab without token | 401 | PASS |
| gateway malformed token | 401 | PASS |
| user token rejected by lab | 401 | PASS |
| user missing exp | 401 | PASS |
| user missing iat | 401 | PASS |
| user missing iss | 401 | PASS |
| user missing aud | 401 | PASS |
| user missing sub | 401 | PASS |
| user missing token_type | 401 | PASS |
| user wrong exp | 401 | PASS |
| user wrong iss | 401 | PASS |
| user wrong aud | 401 | PASS |
| user wrong sub | 401 | PASS |
| user wrong token_type | 401 | PASS |
| user wrong signature | 401 | PASS |
| valid service token | 200 | PASS |
| service token rejected by gateway | 401 | PASS |
| service missing exp | 401 | PASS |
| service missing iat | 401 | PASS |
| service missing iss | 401 | PASS |
| service missing aud | 401 | PASS |
| service missing sub | 401 | PASS |
| service missing token_type | 401 | PASS |
| service wrong exp | 401 | PASS |
| service wrong iss | 401 | PASS |
| service wrong aud | 401 | PASS |
| service wrong sub | 401 | PASS |
| service wrong token_type | 401 | PASS |
| service wrong signature | 401 | PASS |
| reversed dates | 400 | PASS |
| invalid date | 422 | PASS |
| blank term | 400 | PASS |
| limit zero | 422 | PASS |
| limit too large | 422 | PASS |

## Сверка выборки с независимым SQL

Сравниваются все поля студентов, порядок топ-10, количество лекций и курсы периода.

| Термин | Начало | Конец | Студентов | Лекций | Результат |
|---|---|---|---:|---:|---|
| Архитектура бизнеса в высокотехнологичных отраслях | 2025-09-08 | 2026-01-31 | 10 | 9 | PASS |
| Архитектура бизнеса в высокотехнологичных отраслях | 2025-09-08 | 2025-12-31 | 10 | 9 | PASS |
| Архитектура бизнеса в высокотехнологичных отраслях | 2025-09-01 | 2025-09-30 | 10 | 3 | PASS |
| Архитектура бизнеса в высокотехнологичных отраслях | 2025-09-08 | 2025-09-08 | 10 | 1 | PASS |
| Архитектура бизнеса в высокотехнологичных отраслях | 2027-01-01 | 2027-01-31 | 0 | 0 | PASS |
| Разработка мобильных приложений | 2025-09-08 | 2026-01-31 | 10 | 9 | PASS |
| Разработка мобильных приложений | 2025-09-08 | 2025-12-31 | 10 | 9 | PASS |
| Разработка мобильных приложений | 2025-09-01 | 2025-09-30 | 10 | 2 | PASS |
| Разработка мобильных приложений | 2025-09-08 | 2025-09-08 | 0 | 0 | PASS |
| Разработка мобильных приложений | 2027-01-01 | 2027-01-31 | 0 | 0 | PASS |
| Базы данных | 2025-09-08 | 2026-01-31 | 10 | 9 | PASS |
| Базы данных | 2025-09-08 | 2025-12-31 | 10 | 8 | PASS |
| Базы данных | 2025-09-01 | 2025-09-30 | 10 | 1 | PASS |
| Базы данных | 2025-09-08 | 2025-09-08 | 0 | 0 | PASS |
| Базы данных | 2027-01-01 | 2027-01-31 | 0 | 0 | PASS |
| Машинное обучение | 2025-09-08 | 2026-01-31 | 10 | 9 | PASS |
| Машинное обучение | 2025-09-08 | 2025-12-31 | 10 | 7 | PASS |
| Машинное обучение | 2025-09-01 | 2025-09-30 | 10 | 1 | PASS |
| Машинное обучение | 2025-09-08 | 2025-09-08 | 0 | 0 | PASS |
| Машинное обучение | 2027-01-01 | 2027-01-31 | 0 | 0 | PASS |
| Введение | 2025-09-08 | 2026-01-31 | 10 | 4 | PASS |
| Введение | 2025-09-08 | 2025-12-31 | 10 | 4 | PASS |
| Введение | 2025-09-01 | 2025-09-30 | 10 | 4 | PASS |
| Введение | 2025-09-08 | 2025-09-08 | 10 | 1 | PASS |
| Введение | 2027-01-01 | 2027-01-31 | 0 | 0 | PASS |
| квазарнесуществующий | 2025-09-08 | 2026-01-31 | 0 | 0 | PASS |
| квазарнесуществующий | 2025-09-08 | 2025-12-31 | 0 | 0 | PASS |
| квазарнесуществующий | 2025-09-01 | 2025-09-30 | 0 | 0 | PASS |
| квазарнесуществующий | 2025-09-08 | 2025-09-08 | 0 | 0 | PASS |
| квазарнесуществующий | 2027-01-01 | 2027-01-31 | 0 | 0 | PASS |

## Восстановление и согласованность Redis

```json
[
  {
    "name": "partial",
    "status": 200,
    "ttl": 86398,
    "result": "PASS"
  },
  {
    "name": "missing",
    "status": 200,
    "ttl": 86398,
    "result": "PASS"
  },
  {
    "name": "valid but wrong cached identity",
    "status": 503,
    "result": "PASS"
  }
]
```

Исходная карточка и её TTL восстановлены в finally. Повторный запрос после восстановления успешен.

## Партиционирование

Для недель 08.09 и 15.09 план EXPLAIN читает только: attendance_w1, attendance_w2.

```json
[
  {
    "partition": "attendance_w1",
    "count": 2000
  },
  {
    "partition": "attendance_w10",
    "count": 4000
  },
  {
    "partition": "attendance_w11",
    "count": 5013
  },
  {
    "partition": "attendance_w12",
    "count": 5013
  },
  {
    "partition": "attendance_w13",
    "count": 4000
  },
  {
    "partition": "attendance_w14",
    "count": 5013
  },
  {
    "partition": "attendance_w15",
    "count": 5013
  },
  {
    "partition": "attendance_w16",
    "count": 4000
  },
  {
    "partition": "attendance_w17",
    "count": 5013
  },
  {
    "partition": "attendance_w18",
    "count": 3013
  },
  {
    "partition": "attendance_w19",
    "count": 2000
  },
  {
    "partition": "attendance_w2",
    "count": 4000
  },
  {
    "partition": "attendance_w20",
    "count": 1013
  },
  {
    "partition": "attendance_w3",
    "count": 6000
  },
  {
    "partition": "attendance_w4",
    "count": 5013
  },
  {
    "partition": "attendance_w5",
    "count": 5013
  },
  {
    "partition": "attendance_w6",
    "count": 5013
  },
  {
    "partition": "attendance_w7",
    "count": 4000
  },
  {
    "partition": "attendance_w8",
    "count": 5013
  },
  {
    "partition": "attendance_w9",
    "count": 5013
  }
]
```

## Подтверждение нахождения термина в материалах

```json
[
  {
    "lecture_id": "2f51270f-3460-43a3-a7db-5a91c51fcfef",
    "title": "Базы данных: Введение",
    "lecture_type": "Лекция",
    "course_name": "Базы данных",
    "material_fragment": "Курс «Базы данных». Тема: Введение. Порядок пятеро избегать кузнец князь подземный выразить. Да ставить приятель. Посвятить приятель академик лиловый коробка."
  },
  {
    "lecture_id": "66db005e-9488-4285-ac88-d2576831429e",
    "title": "Базы данных: Архитектура",
    "lecture_type": "Лекция",
    "course_name": "Базы данных",
    "material_fragment": "Курс «Базы данных». Тема: Архитектура. Мягкий степь ботинок головка заплакать поговорить. Бочок нервно эпоха домашний.\nСпособ ломать отметить доставать. Покинуть мотоцикл пробовать житель."
  },
  {
    "lecture_id": "184ee3db-691d-4bea-9d1c-92f037702be5",
    "title": "Базы данных: Проектирование",
    "lecture_type": "Лекция",
    "course_name": "Базы данных",
    "material_fragment": "Курс «Базы данных». Тема: Проектирование. Ход угодный левый труп тревога командир строительство. Дорогой дурацкий плод зато остановить войти сверкать.\nНаслаждение важный налево тута июнь. Мгновение товар заявление демократия. При идея голов"
  },
  {
    "lecture_id": "209ebc46-44b6-4c9e-8904-59d78c69e2e8",
    "title": "Базы данных: Тестирование",
    "lecture_type": "Лекция",
    "course_name": "Базы данных",
    "material_fragment": "Курс «Базы данных». Тема: Тестирование. Цвет редактор развитый ботинок запеть. Непривычный прежний непривычный роскошный теория опасность более. Невозможно совет заявление вряд."
  },
  {
    "lecture_id": "854002b0-2aa8-4f4e-8fc4-e8cd68d2a842",
    "title": "Базы данных: Оптимизация",
    "lecture_type": "Лекция",
    "course_name": "Базы данных",
    "material_fragment": "Курс «Базы данных». Тема: Оптимизация. Дорогой низкий правый пастух серьезный написать. Встать что научить коричневый коллектив. Применяться ботинок неудобно услать сынок расстегнуть."
  }
]
```

## Ручная проверка одного студента

```json
{
  "student": {
    "student_id": "1b63205f-cbf8-4149-b6da-99cdd14b256c",
    "student_card_number": "23Б2700",
    "last_name": "Калашников",
    "first_name": "Владлен",
    "patronymic": "Филимонович",
    "email": "petroverofe@example.net",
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
  "classes": [
    {
      "schedule_id": "7d10257c-b3f4-4487-b3bf-de5f8f16fac0",
      "title": "Базы данных: Введение",
      "date": "2025-09-23",
      "is_present": false
    },
    {
      "schedule_id": "7cc96b10-f677-4b06-89e6-614a61458972",
      "title": "Базы данных: Архитектура",
      "date": "2025-10-02",
      "is_present": false
    },
    {
      "schedule_id": "25679f2a-1227-47ac-8dca-6befdbd34a94",
      "title": "Базы данных: Проектирование",
      "date": "2025-10-10",
      "is_present": false
    },
    {
      "schedule_id": "61a651c5-faaa-43fc-894a-8492d88d11dd",
      "title": "Базы данных: Тестирование",
      "date": "2025-10-27",
      "is_present": false
    },
    {
      "schedule_id": "7710199d-59bd-4ac9-8d99-3ab95fc0ccce",
      "title": "Базы данных: Оптимизация",
      "date": "2025-11-12",
      "is_present": false
    },
    {
      "schedule_id": "299606d2-3e14-4965-94c4-e22c4c90cdc4",
      "title": "Базы данных: Безопасность",
      "date": "2025-11-19",
      "is_present": false
    },
    {
      "schedule_id": "fb99ac3e-1383-483b-918f-1972a396fc57",
      "title": "Базы данных: Развертывание",
      "date": "2025-12-11",
      "is_present": false
    },
    {
      "schedule_id": "dbf7fa26-e9b8-4caf-8a93-0d39c13d3c53",
      "title": "Базы данных: Мониторинг",
      "date": "2025-12-24",
      "is_present": false
    }
  ]
}
```

Процент = число is_present=true / число перечисленных занятий × 100. Отсутствующая отметка считается отсутствием.

## Недоступность зависимостей

```json
[
  {
    "service": "redis",
    "unavailable_status": 503,
    "recovered_status": 200
  },
  {
    "service": "lab1-service",
    "unavailable_status": 503,
    "recovered_status": 200
  }
]
```

После каждого временного отключения сервис запущен и повторный отчёт совпадает с исходным.

## Пример запроса и результаты каждого шага

term=Базы данных, period_start=2025-09-08, period_end=2025-12-31, limit=10

```json
{
  "term": "Базы данных",
  "period_start": "2025-09-08",
  "period_end": "2025-12-31",
  "matched_lectures": 8,
  "matched_courses": [
    {
      "course_id": "011bb348-8981-4f35-8107-50bce6d33572",
      "course_name": "Базы данных",
      "semester": 5,
      "lectures_count": 8
    }
  ],
  "students": [
    {
      "student_id": "1b63205f-cbf8-4149-b6da-99cdd14b256c",
      "student_card_number": "23Б2700",
      "last_name": "Калашников",
      "first_name": "Владлен",
      "patronymic": "Филимонович",
      "email": "petroverofe@example.net",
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
      "student_id": "3240d7a1-4027-4b7d-9430-29a9d88f1c94",
      "student_card_number": "23Б1518",
      "last_name": "Гуляева",
      "first_name": "Вера",
      "patronymic": "Харитоновна",
      "email": "stepanovvatslav@example.org",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-11-23",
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
      "student_id": "378e6510-8f10-433e-abe4-2e7db96c1163",
      "student_card_number": "23Б1667",
      "last_name": "Зимина",
      "first_name": "Кира",
      "patronymic": "Макаровна",
      "email": "rogovdenis@example.net",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-14-23",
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
      "student_id": "50ce857f-75c7-4fb6-84a9-1789b2c027e8",
      "student_card_number": "23Б2378",
      "last_name": "Журавлева",
      "first_name": "Екатерина",
      "patronymic": "Романовна",
      "email": "nonna_63@example.com",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-28-23",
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
      "student_id": "664fa663-7e8f-4095-a24c-69b6b24445a7",
      "student_card_number": "23Б1134",
      "last_name": "Силин",
      "first_name": "Иван",
      "patronymic": "Адамович",
      "email": "florentin02@example.com",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-03-23",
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
      "student_id": "76b90472-7470-424c-b9f6-b641063ff61e",
      "student_card_number": "23Б2883",
      "last_name": "Константинова",
      "first_name": "Анастасия",
      "patronymic": "Борисовна",
      "email": "nikanor_2024@example.net",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-38-23",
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
      "student_id": "913e4de2-e0c5-4cb8-bda9-c2a90ed42f1a",
      "student_card_number": "23Б1038",
      "last_name": "Белоусов",
      "first_name": "Никита",
      "patronymic": "Филиппович",
      "email": "panfil87@example.org",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-01-23",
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
      "student_id": "98ae4334-6c12-4ce8-ae34-0454cac5b68c",
      "student_card_number": "23Б1025",
      "last_name": "Силина",
      "first_name": "Наталья",
      "patronymic": "Даниловна",
      "email": "raisa_2011@example.org",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-01-23",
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
      "student_id": "acab8b69-5ba3-4cb5-9399-ad15a37ce1c5",
      "student_card_number": "23Б2496",
      "last_name": "Нестеров",
      "first_name": "Остромир",
      "patronymic": "Геннадиевич",
      "email": "kabanovalidija@example.org",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-30-23",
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
      "student_id": "d4d13d55-1db6-4844-95fa-9483f633cc2d",
      "student_card_number": "23Б1766",
      "last_name": "Пестов",
      "first_name": "Соломон",
      "patronymic": "Дмитриевич",
      "email": "firs_1984@example.com",
      "enrollment_date": "2023-09-01",
      "group_name": "БСБО-16-23",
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
      "result": "групп-кандидатов: 40; только lecture_type = Лекция"
    },
    {
      "store": "MongoDB",
      "action": "organization: кафедра -> институт -> университет",
      "result": "кафедр найдено: 1"
    },
    {
      "store": "Neo4j",
      "action": "StudentGroup -> Schedule -> Lecture <- Course за период, студенты групп",
      "result": "групп: 40, лекций: 8, занятий: 320, студентов: 2000"
    },
    {
      "store": "PostgreSQL",
      "action": "attendance по schedule_id, партиции по week_start_date",
      "result": "отобрано студентов: 10, процент: 0.0% … 0.0%"
    },
    {
      "store": "Redis",
      "action": "HGETALL student:{зачётка} одним pipeline",
      "result": "попаданий: 10, промахов (дочитано из PG): 0"
    }
  ]
}
```

## Дополнительные проверки

- zero attendance: PASS
- sort before rounding: PASS
- secrets isolation: PASS
- Lab1 SELECT role: PASS
- Lab3 tags match PG/Neo4j: PASS
- Отсутствующая карточка PostgreSQL: PASS: controlled InconsistentDataError

Секреты, закрытые ключи и готовые Bearer JWT в журнал не выводятся.
