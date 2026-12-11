CREATE SCHEMA cdc;

-- Представление назначений занятий студентам для Neo4j.
-- "какой студент должен прийти на какое конкретное занятие и есть ли у него явка"


-- Одна строка — один студент на одном конкретном проведении.
CREATE VIEW cdc.assignments AS
SELECT
    sc.id AS schedule_id,
    sc.lecture_id,          
    st.id AS student_id,     
    sc.scheduled_date,     
    COALESCE(a.is_present, false) AS present
    -- Если отметка отсутствует, подтверждённая явка считается false.
FROM schedule sc

-- Находим студентов группы, которой назначено проведение.
JOIN student st ON st.group_id = sc.group_id

-- Находим тему занятия.
JOIN lecture l ON l.id = sc.lecture_id

-- Находим курс, чтобы узнать, является ли он элективом.
JOIN lecture_course c ON c.id = l.course_id

-- Ищем явку этого студента на это проведение в нужной неделе.
-- LEFT JOIN сохраняет назначение даже при отсутствии отметки.
LEFT JOIN attendance a
       ON a.schedule_id = sc.id
      AND a.student_id = st.id
      AND a.week_start_date = sc.week_start_date

-- Обязательный курс назначается всем студентам группы.
-- Для электива проверяем наличие записи студента на курс.
WHERE NOT c.is_elective
   OR EXISTS (
       SELECT 1
       FROM student_course e
       WHERE e.student_id = st.id
         AND e.course_id = c.id
   );


-- Представление вложенных документов университетов для MongoDB.
CREATE VIEW cdc.organization AS

-- Промежуточный результат — массив студентов для каждой группы.
WITH student_lists AS (
    SELECT
        group_id,
        jsonb_agg(                         -- Собираем студентов в массив.
            jsonb_build_object(           -- Создаём объект одного студента.
                '_id', id,
                'student_card_number', student_card_number,
                'full_name', concat_ws(' ', last_name, first_name, patronymic)
            )
            ORDER BY id
        ) AS students
    FROM student
    GROUP BY group_id

-- Массив групп для каждой кафедры.
), group_lists AS (
    SELECT
        g.department_id,
        jsonb_agg(
            jsonb_build_object(
                '_id', g.id,
                'name', g.name,
                'students', COALESCE(s.students, '[]')
                -- Вкладываем студентов. Если их нет — пустой массив.
            )
            ORDER BY g.id
        ) AS groups
    FROM student_group g
    LEFT JOIN student_lists s ON s.group_id = g.id
    GROUP BY g.department_id

-- Массив специальностей для каждой кафедры.
), specialty_lists AS (
    SELECT
        ds.department_id,
        jsonb_agg(
            jsonb_build_object(
                '_id', sp.id,
                'name', sp.name,
                'code', sp.code,
                'is_primary', ds.is_primary
                -- Признак основной связи специальности с кафедрой.
            )
            ORDER BY sp.id
        ) AS specialties
    FROM department_specialty ds
    JOIN specialty sp ON sp.id = ds.specialty_id
    GROUP BY ds.department_id

-- Массив кафедр для каждого института.
), department_lists AS (
    SELECT
        d.institute_id,
        jsonb_agg(
            jsonb_build_object(
                '_id', d.id,
                'name', d.name,
                'short_name', d.short_name,
                'groups', COALESCE(g.groups, '[]'),
                'specialties', COALESCE(sp.specialties, '[]')
                -- Вкладываем подготовленные группы и специальности.
            )
            ORDER BY d.id
        ) AS departments
    FROM department d
    LEFT JOIN group_lists g ON g.department_id = d.id
    LEFT JOIN specialty_lists sp ON sp.department_id = d.id
    GROUP BY d.institute_id

-- Массив институтов для каждого университета.
), institute_lists AS (
    SELECT
        i.university_id,
        jsonb_agg(
            jsonb_build_object(
                '_id', i.id,
                'name', i.name,
                'short_name', i.short_name,
                'departments', COALESCE(d.departments, '[]')
                -- Вкладываем кафедры вместе с группами и студентами.
            )
            ORDER BY i.id
        ) AS institutes
    FROM institute i
    LEFT JOIN department_lists d ON d.institute_id = i.id
    GROUP BY i.university_id
)

-- Итог — одна строка на университет.
-- Столбец id позволяет выбрать вуз, document содержит готовый JSON.
SELECT
    u.id,
    jsonb_build_object(
        '_id', u.id,
        'name', u.name,
        'short_name', u.short_name,
        'institutes', COALESCE(i.institutes, '[]')
    ) AS document
FROM university u
LEFT JOIN institute_lists i ON i.university_id = u.id;


-- Разрешаем пользователю обработчиков обращаться к схеме cdc.
GRANT USAGE ON SCHEMA cdc TO app_lab;

-- Разрешаем читать существующие таблицы и представления этой схемы.
GRANT SELECT ON ALL TABLES IN SCHEMA cdc TO app_lab;