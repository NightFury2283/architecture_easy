# Запуск проекта и защита трёх лабораторных

Это единая инструкция для подготовки и демонстрации проекта. Подробные доказательства, схемы ответа и исходные SQL/Cypher вынесены в отчёты; здесь собраны связи между работами, общий JWT-поток и команды, которые удобно выполнить перед защитой.

## В каком порядке изучать материалы

1. [Общие диаграммы](diagrams/README.md): контекст C4, контейнеры, компоненты и DFD. Сначала объяснить систему целиком, затем раскрывать её части.
2. [ЛР1: подробный разбор](lab1_defense.md) и [основной отчёт](lab1_report.md): распределённая выборка и два JWT.
3. [ЛР2: отчёт и защита](lab2_report.md): плановые слушатели и вместимость одного проведения.
4. [ЛР3: отчёт и защита](lab3_report.md): состав группы, специальные дисциплины и часы по каждому студенту.
5. Фактические журналы: [ЛР1](lab1_test_log.md), [ЛР2](lab2_test_log.md), [ЛР3](lab3_test_log.md). В них указаны параметры и результаты соответствующих прогонов.

Общие C4 и DFD исторически находятся в `docs/diagrams/lab1`, но описывают всю систему. Дополнительные схемы пути запроса находятся в `docs/diagrams/lab2` и `docs/diagrams/lab3`.

## Что делают три работы

| Характеристика | ЛР1 | ЛР2 | ЛР3 |
|---|---|---|---|
| Вопрос | У каких десяти студентов минимальная посещаемость нужных лекций? | Сколько мест нужно для проведения оборудованных занятий? | Сколько специальных лекционных часов запланировано и посещено каждым студентом группы? |
| Вход | Слово/фраза, период, limit | Семестр курса и год набора групп | Название группы и необязательные даты |
| Первичный отбор | Текст материалов через Elasticsearch | `requires_equipment=true` через PostgreSQL | Тип «Лекция», специальный признак и кафедра через PostgreSQL |
| Граф | Расписание, группы и студенты с ELECTED | Расписание и допущенные слушатели | Весь состав группы с ELECTED и отдельно расписание |
| Посещения | PostgreSQL | Не участвуют | PostgreSQL |
| Карточки Redis | Выбранные десять студентов | Не нужны | Все студенты группы |
| Результат | Процент и рейтинг | Курсы, занятия, слушатели и вместимость | Все студенты, курсы, плановые/посещённые часы |

ЛР2 и ЛР3 используют ту же архитектуру, что и первая: собственный контейнер, FastAPI, адаптеры хранилищ, Pydantic-ответ и список промежуточных шагов. Новых очередей, фоновых обработчиков или сервисов восстановления для них нет.

## Архитектура и файлы

Рабочий запуск включает **девять контейнеров**: пять БД, три лабораторные и Gateway. Генератор запускается отдельно вручную. Внешний HTTP-вход — Gateway на `localhost:8000`; порты лабораторных 8001, 8002, 8003 доступны внутри Docker-сети.

| Путь | Назначение |
|---|---|
| `labs/gateway/main.py` | Вход пользователя, проверка пользовательского JWT, выпуск сервисного токена и маршрутизация трёх запросов |
| `labs/lab1/main.py` и `storage.py` | Рейтинг посещаемости; отдельные функции шагов выборки |
| `labs/lab2/main.py` и `storage.py` | Вместимость; поиск кандидатов и агрегация уникальных слушателей |
| `labs/lab3/main.py` и `storage.py` | Часы группы; состав, расписание, посещения и карточки |
| `labs/lab*/schemas.py` | Структура JSON каждой работы |
| `labs/lab*/config.py` | Подключения и открытый ключ, переданные окружением |
| `labs/docker-compose.yml` | Контейнеры, зависимости, проверки готовности и разделение секретов |
| `generator/dataset.py`, `loaders.py`, `generate.py` | Один учебный набор и его загрузка в пять хранилищ |
| `scripts/prepare_local.py` | Первичная подготовка .env и RSA-ключей |

Во всех хранилищах используются одинаковые UUID. PostgreSQL содержит полную модель; Neo4j — учебные связи; MongoDB — организационную иерархию; Redis — карточки по зачётке; Elasticsearch — тексты материалов. Фактическая посещаемость находится только в PostgreSQL.

## Общий путь двух JWT по коду

### Шаг 1 Вход пользователя

Пользователь отправляет логин и пароль на `POST /api/v1/auth/login` в формате `application/x-www-form-urlencoded`. В Swagger это делает кнопка `Authorize`.

В [Gateway](../labs/gateway/main.py) функция `login()` сравнивает данные с `ANALYTICS_USER` и `ANALYTICS_PASSWORD` через `secrets.compare_digest`. Неверный вход возвращает `401`.

### Шаг 2 Пользовательский токен

После успешного входа Gateway создаёт JWT HS256, подписанный своим `JWT_SECRET`. Срок — 12 часов. Ответ содержит `access_token`, `token_type=bearer`, `expires_in=43200`.

Пользовательский JWT нужен для обращения к Gateway. В нём нет пароля.

### Шаг 3 Запрос отчёта

Пользователь отправляет выбранный GET-запрос с `Authorization: Bearer <пользовательский JWT>`.

На каждом маршруте Gateway стоит `Depends(verify_jwt)`. Функция `verify_jwt()` проверяет подпись, срок и назначение, а FastAPI — параметры запроса.

### Шаг 4 Новый сервисный токен

Обработчики `lab1_attendance_report()`, `lab2_classroom_capacity()` и `lab3_group_hours_report()` вызывают общую функцию `forward(base_url, request, audience)`.

Внутри неё `create_service_token(audience)` выпускает **отдельный** RS256 JWT на 60 секунд. Назначение зависит от лабораторной. Шлюз сохраняет путь и query-параметры, заменяет Authorization на сервисный Bearer и обращается к внутреннему сервису.

| Поле | Пользовательский JWT | Сервисный JWT |
|---|---|---|
| Алгоритм | HS256 | RS256 |
| `sub` | Имя пользователя | `api-gateway` |
| `iss` | `api-gateway` | `api-gateway` |
| `aud` | `api-gateway` | `lab1-service`, `lab2-service` или `lab3-service` |
| `token_type` | `user` | `service` |
| `iat` | Время выпуска | Время выпуска |
| `exp` | Выпуск + 12 часов | Выпуск + 60 секунд |

### Шаг 5 Проверка в лабораторной

В каждом `labs/lab*/main.py` функция `verify_service_token()` запускается через `Depends` до аналитического обработчика.

Она принимает только RS256, проверяет подпись открытым RSA-ключом, требует `sub`, `iss`, `aud`, `iat`, `exp`, `token_type` и проверяет ожидаемые значения. Lab2 не принимает токен Lab1: он предназначен другому получателю.

Закрытый ключ находится только у Gateway. Лабораторные получают открытый ключ через Docker secret и могут проверять подписи, но не выпускать сервисные токены. Пользовательский HMAC-секрет и пароль в контейнеры лабораторных не передаются.

### Шаг 6 Расчёт и возврат ответа

После авторизации выполняется обработчик лабораторной. Он возвращает JSON Gateway, а Gateway передаёт пользователю тело и HTTP-статус.

JWT имеет формат `header.payload.signature`. Header и payload можно декодировать без ключа. **Подпись защищает от подмены, а содержимое JWT не зашифровано.** В токен не помещают пароль или закрытый ключ.

`scripts/prepare_local.py` создаёт RSA-ключ 2048 бит. Повторная подготовка сохраняет существующий закрытый ключ и восстанавливает из него открытый. Каталог ключей и локальная .env исключены из Git.

## Короткий путь запроса каждой работы

**ЛР1:** `attendance_report()` → `search_lecture_ids()` в ES → `find_groups()` в PG → `find_group_schedules()` в Neo4j → `find_courses()/count_attended()` в PG → `rank_students()` → `load_profiles()` в Redis → `build_student()`.

**ЛР2:** `classroom_capacity()` → `find_courses()/find_lectures()/find_groups()` в PG → `find_audience()` в Neo4j → `summarize_audience()` → `find_hierarchy()` в MongoDB → DTO курсов, занятий и групп.

**ЛР3:** `group_hours_report()` → `find_group()/find_courses()` в PG → `find_group_students()` и `find_course_schedules()` в Neo4j → `count_attended()` в PG → `load_profiles()` в Redis → `find_hierarchy()` в MongoDB → `build_student_hours()`.

Не нужно заучивать всё содержимое файлов. Важно понимать, какие входные ID передаются дальше и почему очередное хранилище подходит этому шагу.

## Формулы и моменты, о которых могут спросить

- **ЛР1:** `attended / planned × 100`. План считается по подходящим проведениям студента. Нулевые посещения сохраняются; студент без подходящего плана не получает искусственные 0%.
- **ЛР2:** общий охват — объединение уникальных слушателей, вместимость — максимум состава одного группового проведения. У лекции может быть 2000 слушателей во всех группах, а для отдельного проведения требоваться 50 мест.
- **ЛР3:** плановые и посещённые лекции умножаются на 2. Общая трудоёмкость `lecture_course.total_hours` выводится как свойство курса, а часы отчёта рассчитываются по подходящему расписанию.
- **Электив:** связь `ELECTED` задаёт индивидуальную запись. В ЛР3 невыбранный электив остаётся в списке с `is_enrolled=false` и нулевыми часами.
- **Пустой период ЛР3:** группа и её студенты сохраняются; часы нулевые. Состав группы читается отдельно от расписания.
- **Специальная дисциплина:** `is_special_discipline=true`, тип «Лекция» и кафедра лекции равна кафедре группы. `requires_equipment` — другой признак для ЛР2.
- **Партиции:** attendance разделена по неделям; запрос ограничивает недели нужных занятий и позволяет PostgreSQL исключить остальные партиции.

Одна запись `lecture` описывает занятие программы, а `schedule` — его проведение у конкретной группы. Например, восемь лекций могут дать 320 проведений у 40 групп; для отдельного студента план при этом равен восьми.

## Порядок демонстрации в браузере

![Swagger Gateway: вход и маршруты трёх лабораторных](screenshots/swagger_gateway.png)

1. Показать контекст C4, контейнеры, компоненты и DFD. На DFD объяснить внешнюю сущность, процессы, хранилища и направления данных.
2. Открыть [Swagger](http://localhost:8000/docs). Использовать именно `http`, порт `8000`.
3. Нажать `Authorize`, ввести username/password из `labs/.env`. `client_id` и `client_secret` оставить пустыми. Нажать кнопку авторизации в диалоге и закрыть диалог.
4. В маршруте нужной работы нажать `Try it out`, заполнить параметры и `Execute`.
5. Сначала показать `steps`, затем содержимое отчёта и формулу одного показателя.

| Работа | Параметры | На что обратить внимание |
|---|---|---|
| ЛР1 | `term=Базы данных`, `period_start=2025-09-08`, `period_end=2025-12-31`, `limit=10` | Десять студентов; план, посещения, процент; четыре хранилища; группа, специальность и кафедра из PostgreSQL |
| ЛР2 | `semester=5`, `enrollment_year=2023` | Курсы и оборудованные занятия обоих типов; число слушателей и вместимость |
| ЛР3 | `group_name=БСБО-01-23`, те же даты | Все студенты группы, специальные курсы и часы |
| ЛР3, полный план | Та же группа, оба поля дат пустые | План за всё расписание; разные часы у выбравших/не выбравших электив |
| ЛР3, пустой период | Та же группа, `2027-01-01` — `2027-01-31` | Студенты сохранены с нулевыми часами |

В подготовленном наборе полный план студента по специальным лекциям составляет 36 часов без электива и 54 с выбранным элективом. При ограничении периода план становится меньше согласно расписанию.

В Swagger не нужно вручную получать или вставлять сервисный JWT: его автоматически выпускает Gateway. После перезагрузки страницы при необходимости снова выполните `Authorize`. Специальные настройки CORS, cookies или расширения браузера для этой демонстрации не нужны: Swagger и API открываются на одном адресе Gateway.

Учебный набор относится к осени **2025 года** и январю 2026 года. Запрос за текущую осень 2026 года может корректно оказаться пустым.

## Проверки и чтение ошибок

Итоговые прогоны 14.11.2026: ЛР1 — 37 HTTP/JWT-проверок, 30 SQL-сравнений и 3 сценария карточек Redis; ЛР2 — 13 HTTP/JWT-проверок и 24 SQL-сравнения; ЛР3 — 16 HTTP/JWT-проверок и 18 SQL-сравнений. Все успешны; сервисы в этих прогонах не останавливались. В Edge отдельно проверены отображение трёх маршрутов, вход через `Authorize` и выполнение ЛР2 через `Execute` (HTTP 200, четыре курса). PowerShell-вход и запрос ЛР3 из этой инструкции также выполнены успешно.

| Результат | Что проверить |
|---|---|
| `401` | Вход, срок пользовательского токена; для внутренних вызовов — правильный сервисный получатель |
| `400` | Пробелы вместо имени/термина, обратный порядок дат |
| `404` в ЛР3 | Точное название группы |
| `422` | Обязательные параметры, формат даты и числовые ограничения |
| `503` | Состояние контейнеров и согласованность обязательных проекций |
| `200` с пустыми данными | Есть ли подходящие занятия для заданного среза |

Команды обычной проверки:

```powershell
python tests/run_checks.py
python tests/verify_lab2.py
python tests/verify_lab3.py
```

Если используется созданное ниже виртуальное окружение, вместо `python` можно вызывать `.\.venv\Scripts\python.exe`. ЛР1 по умолчанию не останавливает контейнеры; у проверки отказов есть отдельный флаг `--check-outages`. Для защиты эти дополнительные остановки не требуются. Скрипты ЛР2–3 проверяют HTTP/JWT и сравнивают результат с независимым SQL; статус конкретного прогона читается в журнале соответствующей работы.

## Подготовка только для первого запуска

Все дальнейшие команды выполняются из папки проекта. На этом компьютере:

```powershell
Set-Location -LiteralPath 'C:\Users\Aleksandr\Desktop\subjects\Architecture\practice01-databases'
```

Нужны Docker Desktop с Linux-контейнерами и Docker Compose 2.20+. Подготовка окружения Python и ключей выполняется один раз:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install cryptography
.\.venv\Scripts\python.exe scripts/prepare_local.py
```

Команда подготовки сохраняет существующие секреты, создаёт отсутствующие и генерирует RSA-ключи. Она не загружает данные в базы.

**Текущие учебные данные уже подготовлены.** Генератор запускается вручную только для намеренной повторной загрузки и перезаписывает данные всех пяти хранилищ:

```powershell
docker compose run --build --rm generator
```

Для обычного запуска и демонстрации эта команда не нужна. По умолчанию генератор создаёт seed 42, 40 групп по 50 студентов. Профиль `seed` исключает его из обычного `up`.

## Команды запуска и демонстрации трёх запросов

### 1 Запустить рабочие контейнеры

```powershell
docker compose up -d --build --wait postgres redis mongodb neo4j elasticsearch lab1-service lab2-service lab3-service api-gateway
docker compose ps
```

Ожидаются пять БД, три лабораторные и Gateway. Генератор не должен быть постоянно работающим сервисом. Swagger доступен по адресу `http://localhost:8000/docs`.

### 2 Авторизоваться в PowerShell

Выполните этот блок в той же PowerShell-сессии, где будут запросы. Учётные данные читаются из локальной .env, результат входа сохраняется в переменную. Пароль и JWT не печатаются:

```powershell
$ErrorActionPreference = 'Stop'
$config = ConvertFrom-StringData -StringData (Get-Content -Raw -Encoding UTF8 -LiteralPath '.\labs\.env')
$baseUrl = 'http://localhost:8000'
$loginResult = Invoke-RestMethod -Method Post -Uri "$baseUrl/api/v1/auth/login" `
    -ContentType 'application/x-www-form-urlencoded' `
    -Body @{ username = $config.ANALYTICS_USER; password = $config.ANALYTICS_PASSWORD }
$headers = @{ Authorization = "Bearer $($loginResult.access_token)" }
```

Файл шаблона этого проекта содержит простые строки `KEY=value`. Не выводите `$config`, `$loginResult` или `$headers` на экран: там находятся секретные значения.

### 3 ЛР1 — минимальная посещаемость

```powershell
$term = [uri]::EscapeDataString('Базы данных')
$lab1 = Invoke-RestMethod -Headers $headers -Uri "$baseUrl/api/v1/labs/lab1/attendance-report?term=$term&period_start=2025-09-08&period_end=2025-12-31&limit=10"
$lab1.steps | Format-Table -AutoSize
$lab1.students | Select-Object student_card_number,last_name,first_name,planned_lectures,attended_lectures,attendance_percent
```

### 4 ЛР2 — слушатели и вместимость

```powershell
$lab2 = Invoke-RestMethod -Headers $headers -Uri "$baseUrl/api/v1/labs/lab2/classroom-capacity?semester=5&enrollment_year=2023"
$lab2.steps | Format-Table -AutoSize
$lab2.courses | Select-Object course_name,total_enrolled_students,required_room_capacity
$lab2.courses | ForEach-Object {
    $courseName = $_.course_name
    $_.lectures | Select-Object @{Name='course';Expression={$courseName}},title,lecture_type,total_listeners_count,required_room_capacity
}
```

### 5 ЛР3 — часы группы за период

```powershell
$group = [uri]::EscapeDataString('БСБО-01-23')
$lab3 = Invoke-RestMethod -Headers $headers -Uri "$baseUrl/api/v1/labs/lab3/group-hours-report?group_name=$group&period_start=2025-09-08&period_end=2025-12-31"
$lab3.steps | Format-Table -AutoSize
$lab3.group | Format-List
$lab3.students | Select-Object student_card_number,last_name,first_name,total_planned_hours,total_attended_hours
$lab3.students[0].courses | Select-Object course_name,is_enrolled,planned_lectures,attended_lectures,planned_hours,attended_hours
```

Полный план без дат:

```powershell
$fullPlan = Invoke-RestMethod -Headers $headers -Uri "$baseUrl/api/v1/labs/lab3/group-hours-report?group_name=$group"
$fullPlan.students | Select-Object student_card_number,last_name,total_planned_hours,total_attended_hours
```

### 6 При необходимости показать контрольные счётчики

Это читающий SQL-запрос; он не меняет данные:

```powershell
docker compose exec -T postgres psql -U admin -d practice_db -c "SELECT (SELECT count(*) FROM student) AS students, (SELECT count(*) FROM student_group) AS groups, (SELECT count(*) FROM lecture) AS program_lessons, (SELECT count(*) FROM schedule) AS scheduled_classes, (SELECT count(*) FROM attendance) AS attendance_marks;"
```

Для подготовленного seed 42 ожидаются 2000 студентов, 40 групп, 48 занятий программы, 1920 проведений и 84156 отметок. Для доказательства правильности каждого отчёта используйте `steps` и журнал его независимой SQL-проверки.
