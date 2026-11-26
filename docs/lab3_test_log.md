# ЛР3 — фактический журнал проверки

> Исторический прогон предыдущей модели. Для актуальных маршрутов используйте `python tests/verify_graph_reports.py`.

Прогон: 2026-11-14T08:09:35+03:00.

Проверка использует реальные HTTP-запросы и полный независимый SQL-эталон PostgreSQL. Ожидаемые данные не берутся из Neo4j, Redis, MongoDB или production SQL/functions. Сервисы не останавливаются; исходные данные не изменяются.

## HTTP, JWT и регрессия ЛР1–2

| Проверка | HTTP |
|---|---:|
| Gateway without JWT | 401 |
| Lab3 without JWT | 401 |
| User JWT directly to Lab3 | 401 |
| lab1-service JWT rejected by Lab3 | 401 |
| lab2-service JWT rejected by Lab3 | 401 |
| Lab3 service JWT accepted | 200 |
| expired service JWT | 401 |
| wrong service token type | 401 |
| service JWT without exp | 401 |
| unknown group | 404 |
| blank group | 400 |
| reversed dates | 400 |
| invalid date | 422 |
| missing group | 422 |
| Lab1 regression through Gateway | 200 |
| Lab2 regression through Gateway | 200 |

## Независимое SQL-сравнение

Сравниваются полные поля группы, всех 50 студентов, каждого специального курса, порядок строк, is_enrolled, план/посещения и часы. Периоды включительны; прочерк означает отсутствие границы.

| Группа | Начало | Конец | Студентов | Курсов у студента | План часов | Посещено часов | Записаны на электив | Результат |
|---|---|---|---:|---:|---:|---:|---:|---|
| БСБО-01-23 | — | — | 50 | 3 | 2340 | 1450 | 30 | PASS |
| БСБО-01-23 | 2025-09-08 | 2025-12-31 | 50 | 3 | 2120 | 1308 | 30 | PASS |
| БСБО-01-23 | 2025-09-01 | 2025-09-30 | 50 | 3 | 360 | 222 | 30 | PASS |
| БСБО-01-23 | 2027-01-01 | 2027-01-31 | 50 | 3 | 0 | 0 | 30 | PASS |
| БСБО-01-23 | 2025-11-01 | — | 50 | 3 | 1360 | 860 | 30 | PASS |
| БСБО-01-23 | — | 2025-10-31 | 50 | 3 | 980 | 590 | 30 | PASS |
| БСБО-20-23 | — | — | 50 | 3 | 2178 | 1464 | 21 | PASS |
| БСБО-20-23 | 2025-09-08 | 2025-12-31 | 50 | 3 | 1994 | 1342 | 21 | PASS |
| БСБО-20-23 | 2025-09-01 | 2025-09-30 | 50 | 3 | 342 | 240 | 21 | PASS |
| БСБО-20-23 | 2027-01-01 | 2027-01-31 | 50 | 3 | 0 | 0 | 21 | PASS |
| БСБО-20-23 | 2025-11-01 | — | 50 | 3 | 1252 | 830 | 21 | PASS |
| БСБО-20-23 | — | 2025-10-31 | 50 | 3 | 926 | 634 | 21 | PASS |
| БСБО-40-23 | — | — | 50 | 3 | 2268 | 1440 | 26 | PASS |
| БСБО-40-23 | 2025-09-08 | 2025-12-31 | 50 | 3 | 2064 | 1320 | 26 | PASS |
| БСБО-40-23 | 2025-09-01 | 2025-09-30 | 50 | 3 | 352 | 216 | 26 | PASS |
| БСБО-40-23 | 2027-01-01 | 2027-01-31 | 50 | 3 | 0 | 0 | 26 | PASS |
| БСБО-40-23 | 2025-11-01 | — | 50 | 3 | 1312 | 846 | 26 | PASS |
| БСБО-40-23 | — | 2025-10-31 | 50 | 3 | 956 | 594 | 26 | PASS |

## Основной запрос: БСБО-01-23, без ограничения периода

```json
{
  "group": {
    "group_id": "6b65a6a4-8b81-48f6-b38a-088ca65ed389",
    "group_name": "БСБО-01-23",
    "enrollment_year": 2023,
    "curator": "Козлова Ирина Ефимовна",
    "specialty_id": "bd9c66b3-ad3c-4d6d-9a3d-1fa7bc8960a9",
    "specialty_name": "Информационные системы и технологии",
    "specialty_code": "09.03.02",
    "degree_level": "Бакалавриат",
    "duration_years": 4,
    "department_id": "17fc695a-07a0-4a6e-8822-e8f36c031199",
    "department_name": "Кафедра КБ-3 «Разработка программных решений»",
    "institute_id": "23b8c1e9-3924-46de-beb1-3b9046685257",
    "institute_name": "Институт кибербезопасности и цифровых технологий",
    "university_id": "bdd640fb-0667-4ad1-9c80-317fa3b1799d",
    "university_name": "РТУ МИРЭА",
    "student_count": 50
  },
  "courses_summary": [
    {
      "course_name": "Базы данных",
      "enrolled_students": 50,
      "planned_hours": 900,
      "attended_hours": 582
    },
    {
      "course_name": "Машинное обучение",
      "enrolled_students": 30,
      "planned_hours": 540,
      "attended_hours": 312
    },
    {
      "course_name": "Разработка мобильных приложений",
      "enrolled_students": 50,
      "planned_hours": 900,
      "attended_hours": 556
    }
  ]
}
```

## Результаты каждого шага

```json
[
  {
    "store": "PostgreSQL",
    "action": "группа; курсы специальности и специальные лекции её кафедры",
    "result": "студентов по мастеру: 50, курсов: 3, лекций: 27"
  },
  {
    "store": "Neo4j",
    "action": "состав группы и ELECTED отдельно от расписания специальных лекций за период",
    "result": "студентов: 50, курсов с расписанием: 3, занятий: 27"
  },
  {
    "store": "PostgreSQL",
    "action": "attendance по студентам и schedule_id; недельные партиции выбранных занятий",
    "result": "пар студент–курс с отметками: 130, посещённых занятий: 725"
  },
  {
    "store": "Redis",
    "action": "pipeline HGETALL по зачёткам; неполные карточки восстанавливаются из PostgreSQL",
    "result": "карточек: 50, восстановлено: 0"
  },
  {
    "store": "MongoDB",
    "action": "organization: кафедра -> институт -> университет",
    "result": "институт и вуз группы найдены"
  },
  {
    "store": "Lab3",
    "action": "одна лекция = два академических часа; сборка строк всех студентов и курсов",
    "result": "студентов: 50, плановых часов: 2340, посещённых часов: 1450"
  }
]
```

## Полный пример одного студента

В JSON-файле сохранён полный ответ со всеми 50 студентами.

```json
{
  "student_id": "3eabedcb-baa8-4dd4-88bd-64072bcfbe01",
  "student_card_number": "23Б1013",
  "first_name": "Оксана",
  "last_name": "Баранова",
  "patronymic": "Захаровна",
  "email": "krilovfeliks@example.net",
  "enrollment_date": "2023-09-01",
  "group_id": "6b65a6a4-8b81-48f6-b38a-088ca65ed389",
  "department_id": "17fc695a-07a0-4a6e-8822-e8f36c031199",
  "courses": [
    {
      "course_id": "011bb348-8981-4f35-8107-50bce6d33572",
      "course_name": "Базы данных",
      "specialty_id": "bd9c66b3-ad3c-4d6d-9a3d-1fa7bc8960a9",
      "semester": 5,
      "total_hours": 108,
      "is_elective": false,
      "is_enrolled": true,
      "planned_lectures": 9,
      "attended_lectures": 7,
      "planned_hours": 18,
      "attended_hours": 14
    },
    {
      "course_id": "ec9a799e-1943-4791-b9b0-7ec4f93c8859",
      "course_name": "Машинное обучение",
      "specialty_id": "bd9c66b3-ad3c-4d6d-9a3d-1fa7bc8960a9",
      "semester": 5,
      "total_hours": 72,
      "is_elective": true,
      "is_enrolled": true,
      "planned_lectures": 9,
      "attended_lectures": 7,
      "planned_hours": 18,
      "attended_hours": 14
    },
    {
      "course_id": "2bf95861-4827-4440-b6d9-fe1731094211",
      "course_name": "Разработка мобильных приложений",
      "specialty_id": "bd9c66b3-ad3c-4d6d-9a3d-1fa7bc8960a9",
      "semester": 5,
      "total_hours": 144,
      "is_elective": false,
      "is_enrolled": true,
      "planned_lectures": 9,
      "attended_lectures": 8,
      "planned_hours": 18,
      "attended_hours": 16
    }
  ],
  "total_planned_hours": 54,
  "total_attended_hours": 44
}
```

Плановые часы = число подходящих Schedule × 2. Посещённые часы = число истинных отметок этих занятий × 2. Невыбранный электив остаётся с is_enrolled=false и нулём часов; пустой период сохраняет все строки и сам факт записи.

## Дополнительные проверки

- all 50 students retained: PASS
- complete group/student/course DTOs: PASS
- zero hours in empty period: PASS
- elective enrollment independent of period: PASS
- inclusive and one-sided periods: PASS
- hours from distinct Schedule, not course.total_hours: PASS
- alphabetical student order: PASS
- secret isolation: PASS
- 2000 students unchanged: PASS
