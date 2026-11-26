# ЛР2 — фактический журнал проверки

> Исторический прогон предыдущей модели. Для актуальных маршрутов используйте `python tests/verify_graph_reports.py`.

Прогон: 2026-11-14T07:58:56+03:00.

Проверка использует реальные HTTP и хранилища. SQL-эталон строится по полной реляционной модели без Neo4j и MongoDB. Базы не изменяются; сервисы не останавливаются.

## HTTP и JWT

| Проверка | HTTP |
|---|---:|
| Gateway without JWT | 401 |
| Lab2 without JWT | 401 |
| User JWT directly to Lab2 | 401 |
| Lab1 service JWT rejected by Lab2 | 401 |
| Lab2 service JWT accepted | 200 |
| expired | 401 |
| wrong type | 401 |
| service JWT without exp | 401 |
| semester zero | 422 |
| semester above 12 | 422 |
| invalid year | 422 |
| missing year | 422 |
| Lab1 regression through Gateway | 200 |

## Независимое SQL-сравнение

Сравнены все поля курсов/занятий/групп, состав результата, уникальные слушатели и вместимость.

| Семестр | Год набора | Курсов | Занятий | Результат |
|---:|---:|---:|---:|---|
| 1 | 2022 | 0 | 0 | PASS |
| 1 | 2023 | 0 | 0 | PASS |
| 1 | 2024 | 0 | 0 | PASS |
| 2 | 2022 | 0 | 0 | PASS |
| 2 | 2023 | 0 | 0 | PASS |
| 2 | 2024 | 0 | 0 | PASS |
| 3 | 2022 | 0 | 0 | PASS |
| 3 | 2023 | 0 | 0 | PASS |
| 3 | 2024 | 0 | 0 | PASS |
| 4 | 2022 | 0 | 0 | PASS |
| 4 | 2023 | 0 | 0 | PASS |
| 4 | 2024 | 0 | 0 | PASS |
| 5 | 2022 | 0 | 0 | PASS |
| 5 | 2023 | 4 | 24 | PASS |
| 5 | 2024 | 0 | 0 | PASS |
| 6 | 2022 | 0 | 0 | PASS |
| 6 | 2023 | 0 | 0 | PASS |
| 6 | 2024 | 0 | 0 | PASS |
| 7 | 2022 | 0 | 0 | PASS |
| 7 | 2023 | 0 | 0 | PASS |
| 7 | 2024 | 0 | 0 | PASS |
| 8 | 2022 | 0 | 0 | PASS |
| 8 | 2023 | 0 | 0 | PASS |
| 8 | 2024 | 0 | 0 | PASS |

## Основной запрос: 5 / 2023

```json
[
  {
    "course": "Архитектура бизнеса в высокотехнологичных отраслях",
    "lessons": 3,
    "total_listeners": 2000,
    "required_capacity": 50
  },
  {
    "course": "Базы данных",
    "lessons": 8,
    "total_listeners": 2000,
    "required_capacity": 50
  },
  {
    "course": "Машинное обучение",
    "lessons": 6,
    "total_listeners": 1013,
    "required_capacity": 36
  },
  {
    "course": "Разработка мобильных приложений",
    "lessons": 7,
    "total_listeners": 2000,
    "required_capacity": 50
  }
]
```

## Промежуточные результаты каждого шага

```json
[
  {
    "store": "PostgreSQL",
    "action": "семестр курса, год набора; lecture.requires_equipment = true",
    "result": "курсов-кандидатов: 4, занятий: 24, групп: 40"
  },
  {
    "store": "Neo4j",
    "action": "StudentGroup -> Schedule -> Lecture <- Course; MEMBER_OF, ELECTED",
    "result": "назначенных занятий программы: 24, проведений: 960, уникальных слушателей: 2000"
  },
  {
    "store": "MongoDB",
    "action": "кафедра занятия -> институт -> университет (find + projection)",
    "result": "кафедр найдено: 2"
  },
  {
    "store": "Python",
    "action": "уникальные слушатели; вместимость = максимум состава отдельного проведения",
    "result": "курсов в отчёте: 4, занятий: 24"
  }
]
```

## Пример полных полей курса и занятия

Показано одно занятие и первые три группы; полный JSON сохранён отдельно.

```json
{
  "course_id": "b73f6e64-378d-4f8d-8761-f9da039479c1",
  "course_name": "Архитектура бизнеса в высокотехнологичных отраслях",
  "semester": 5,
  "total_hours": 72,
  "is_elective": false,
  "specialty_id": "bd9c66b3-ad3c-4d6d-9a3d-1fa7bc8960a9",
  "specialty_name": "Информационные системы и технологии",
  "specialty_code": "09.03.02",
  "degree_level": "Бакалавриат",
  "specialty_duration_years": 4,
  "total_enrolled_students": 2000,
  "required_room_capacity": 50,
  "lectures": [
    {
      "lecture_id": "bba8e166-89f9-443e-ab07-4c79bbe43aa7",
      "course_id": "b73f6e64-378d-4f8d-8761-f9da039479c1",
      "title": "Архитектура бизнеса в высокотехнологичных отраслях: Архитектура",
      "annotation": "Курс «Архитектура бизнеса в высокотехнологичных отраслях». Тема: Архитектура. Процесс природа висеть костер дыхание демократия миф правление. Предоставить отдел монета болото. Выраженный металл народ хотеть.",
      "lecture_type": "Лекция",
      "order_number": 2,
      "requires_equipment": true,
      "is_special_discipline": false,
      "department_id": "972a8469-1641-4f82-8b9d-2434e465e150",
      "department_name": "Кафедра финансового учета и контроля",
      "institute_name": "Институт кибербезопасности и цифровых технологий",
      "university_name": "РТУ МИРЭА",
      "scheduled_classes_count": 40,
      "total_listeners_count": 2000,
      "required_room_capacity": 50,
      "groups": [
        {
          "group_id": "6b65a6a4-8b81-48f6-b38a-088ca65ed389",
          "group_name": "БСБО-01-23",
          "enrollment_year": 2023,
          "listeners_count": 50,
          "scheduled_classes_count": 1
        },
        {
          "group_id": "7c441fe7-ab42-40a7-874a-493b3ceddf2d",
          "group_name": "БСБО-02-23",
          "enrollment_year": 2023,
          "listeners_count": 50,
          "scheduled_classes_count": 1
        },
        {
          "group_id": "3c9ad14c-ee0c-4eb5-acfe-db992790cebd",
          "group_name": "БСБО-03-23",
          "enrollment_year": 2023,
          "listeners_count": 50,
          "scheduled_classes_count": 1
        }
      ]
    }
  ]
}
```

## Дополнительные проверки

- deduplication: PASS
- empty group: PASS
- both lesson types: PASS
- secret isolation: PASS
- 2000 students unchanged: PASS
