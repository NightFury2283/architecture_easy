-- Для существующего тома; init-scripts выполняются только при первом запуске PostgreSQL.
BEGIN;
ALTER TABLE lecture ADD COLUMN IF NOT EXISTS department_id UUID REFERENCES department(id);
ALTER TABLE lecture ADD COLUMN IF NOT EXISTS is_special_discipline BOOLEAN NOT NULL DEFAULT false;
UPDATE lecture l
SET department_id = ds.department_id
FROM lecture_course c
JOIN department_specialty ds ON ds.specialty_id = c.specialty_id AND ds.is_primary
WHERE l.course_id = c.id AND l.department_id IS NULL;
ALTER TABLE lecture ALTER COLUMN department_id SET NOT NULL;
COMMIT;
