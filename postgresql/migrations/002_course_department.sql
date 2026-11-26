-- Кафедру старого курса можно восстановить, если все его занятия вела одна кафедра.
BEGIN;
ALTER TABLE lecture_course ADD COLUMN IF NOT EXISTS department_id UUID REFERENCES department(id);
UPDATE lecture_course c SET department_id = owner.department_id
FROM (
    SELECT course_id, min(department_id::text)::uuid AS department_id
    FROM lecture GROUP BY course_id HAVING count(DISTINCT department_id) = 1
) owner WHERE c.id = owner.course_id AND c.department_id IS NULL;
-- Для неоднозначного или пустого курса сначала явно задайте кафедру владельца.
ALTER TABLE lecture_course ALTER COLUMN department_id SET NOT NULL;
ALTER TABLE lecture DROP COLUMN IF EXISTS is_special_discipline;
COMMIT;
