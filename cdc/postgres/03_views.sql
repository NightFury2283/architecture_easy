-- Read models used for joining events that arrive on different topics.
CREATE SCHEMA cdc;
CREATE VIEW cdc.assignments AS
SELECT sc.id AS schedule_id, sc.lecture_id, st.id AS student_id, sc.scheduled_date,
       COALESCE(a.is_present, false) AS present
FROM schedule sc
JOIN student st ON st.group_id = sc.group_id
JOIN lecture l ON l.id = sc.lecture_id
JOIN lecture_course c ON c.id = l.course_id
LEFT JOIN attendance a ON a.schedule_id = sc.id AND a.student_id = st.id
                       AND a.week_start_date = sc.week_start_date
WHERE NOT c.is_elective OR EXISTS (
    SELECT 1 FROM student_course e WHERE e.student_id = st.id AND e.course_id = c.id
);

CREATE VIEW cdc.organization AS
WITH student_lists AS (
    SELECT group_id, jsonb_agg(jsonb_build_object('_id', id, 'student_card_number', student_card_number,
        'full_name', concat_ws(' ', last_name, first_name, patronymic)) ORDER BY id) AS students
    FROM student GROUP BY group_id
), group_lists AS (
    SELECT g.department_id, jsonb_agg(jsonb_build_object('_id', g.id, 'name', g.name,
        'students', COALESCE(s.students, '[]')) ORDER BY g.id) AS groups
    FROM student_group g LEFT JOIN student_lists s ON s.group_id = g.id GROUP BY g.department_id
), specialty_lists AS (
    SELECT ds.department_id, jsonb_agg(jsonb_build_object('_id', sp.id, 'name', sp.name,
        'code', sp.code, 'is_primary', ds.is_primary) ORDER BY sp.id) AS specialties
    FROM department_specialty ds JOIN specialty sp ON sp.id = ds.specialty_id GROUP BY ds.department_id
), department_lists AS (
    SELECT d.institute_id, jsonb_agg(jsonb_build_object('_id', d.id, 'name', d.name,
        'short_name', d.short_name, 'groups', COALESCE(g.groups, '[]'),
        'specialties', COALESCE(sp.specialties, '[]')) ORDER BY d.id) AS departments
    FROM department d LEFT JOIN group_lists g ON g.department_id = d.id
    LEFT JOIN specialty_lists sp ON sp.department_id = d.id GROUP BY d.institute_id
), institute_lists AS (
    SELECT i.university_id, jsonb_agg(jsonb_build_object('_id', i.id, 'name', i.name,
        'short_name', i.short_name, 'departments', COALESCE(d.departments, '[]')) ORDER BY i.id) AS institutes
    FROM institute i LEFT JOIN department_lists d ON d.institute_id = i.id GROUP BY i.university_id
)
SELECT u.id, jsonb_build_object('_id', u.id, 'name', u.name, 'short_name', u.short_name,
    'institutes', COALESCE(i.institutes, '[]')) AS document
FROM university u LEFT JOIN institute_lists i ON i.university_id = u.id;
GRANT USAGE ON SCHEMA cdc TO app_lab;
GRANT SELECT ON ALL TABLES IN SCHEMA cdc TO app_lab;
