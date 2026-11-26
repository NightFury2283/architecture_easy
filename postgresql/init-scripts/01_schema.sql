-- Подключаем расширение для генерации UUID
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- роли пользователей БД
CREATE ROLE app_loader LOGIN PASSWORD 'loader_pw';
CREATE ROLE app_lab    LOGIN PASSWORD 'lab_pw';

-- функция для аудита
CREATE OR REPLACE FUNCTION set_audit() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    NEW.created_at := now();
    NEW.created_by := current_user;
  END IF;
  NEW.updated_at := now();
  NEW.updated_by := current_user;
  RETURN NEW;
END $$ LANGUAGE plpgsql;

-- ================= ТАБЛИЦЫ =================

CREATE TABLE university (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name VARCHAR NOT NULL UNIQUE,
  short_name VARCHAR,
  address TEXT,
  founded_year INT,
  created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT DEFAULT current_user,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT DEFAULT current_user
);

CREATE TABLE institute (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  university_id UUID NOT NULL REFERENCES university(id),
  name VARCHAR NOT NULL,
  short_name VARCHAR,
  dean VARCHAR,
  created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT DEFAULT current_user,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT DEFAULT current_user
);

CREATE TABLE department (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  institute_id UUID NOT NULL REFERENCES institute(id),
  name VARCHAR NOT NULL,
  short_name VARCHAR,
  head VARCHAR,
  created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT DEFAULT current_user,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT DEFAULT current_user
);

CREATE TABLE specialty (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name VARCHAR NOT NULL,
  code VARCHAR NOT NULL UNIQUE,
  degree_level VARCHAR NOT NULL,
  duration_years INT,
  created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT DEFAULT current_user,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT DEFAULT current_user
);

-- Связь M:N между кафедрой и специальностью
CREATE TABLE department_specialty (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  department_id UUID NOT NULL REFERENCES department(id),
  specialty_id UUID NOT NULL REFERENCES specialty(id),
  is_primary BOOLEAN DEFAULT false,
  created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT DEFAULT current_user,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT DEFAULT current_user,
  UNIQUE (department_id, specialty_id)
);

CREATE TABLE lecture_course (
  department_id UUID NOT NULL REFERENCES department(id),
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  specialty_id UUID NOT NULL REFERENCES specialty(id),
  name VARCHAR NOT NULL,
  semester INT NOT NULL,
  total_hours INT,
  is_elective BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT DEFAULT current_user,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT DEFAULT current_user
);

CREATE TABLE lecture (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  course_id UUID NOT NULL REFERENCES lecture_course(id),
  department_id UUID NOT NULL REFERENCES department(id),
  title VARCHAR NOT NULL,
  annotation TEXT,
  lecture_type VARCHAR NOT NULL,
  order_number INT NOT NULL,
  requires_equipment BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT DEFAULT current_user,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT DEFAULT current_user
);

CREATE TABLE lecture_material (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  lecture_id UUID NOT NULL REFERENCES lecture(id),
  content_type VARCHAR NOT NULL,
  content_text TEXT,
  file_url VARCHAR,
  metadata JSONB,
  created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT DEFAULT current_user,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT DEFAULT current_user
);

CREATE TABLE student_group (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  specialty_id UUID NOT NULL REFERENCES specialty(id),
  department_id UUID NOT NULL REFERENCES department(id),
  name VARCHAR NOT NULL UNIQUE,
  enrollment_year INT NOT NULL,
  curator VARCHAR,
  created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT DEFAULT current_user,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT DEFAULT current_user
);

CREATE TABLE student (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  group_id UUID NOT NULL REFERENCES student_group(id),
  department_id UUID NOT NULL REFERENCES department(id),
  first_name VARCHAR NOT NULL,
  last_name VARCHAR NOT NULL,
  patronymic VARCHAR,
  student_card_number VARCHAR NOT NULL UNIQUE,
  email VARCHAR UNIQUE,
  enrollment_date DATE,
  created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT DEFAULT current_user,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT DEFAULT current_user
);

-- Запись студента на курс по выбору (M:N студент и курс)
CREATE TABLE student_course (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  student_id UUID NOT NULL REFERENCES student(id),
  course_id UUID NOT NULL REFERENCES lecture_course(id),
  created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT DEFAULT current_user,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT DEFAULT current_user,
  UNIQUE (student_id, course_id)
);

CREATE TABLE schedule (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  lecture_id UUID NOT NULL REFERENCES lecture(id),
  group_id UUID NOT NULL REFERENCES student_group(id),
  scheduled_date DATE NOT NULL,
  week_start_date DATE NOT NULL,
  start_time TIME NOT NULL,
  end_time TIME NOT NULL,
  classroom VARCHAR NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT DEFAULT current_user,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT DEFAULT current_user
);

-- Журнал посещений
CREATE TABLE attendance (
  id UUID DEFAULT gen_random_uuid(),
  schedule_id UUID NOT NULL REFERENCES schedule(id),
  student_id UUID NOT NULL REFERENCES student(id),
  week_start_date DATE NOT NULL,
  is_present BOOLEAN NOT NULL,
  marked_at TIMESTAMP,
  created_at TIMESTAMPTZ DEFAULT now(), created_by TEXT DEFAULT current_user,
  updated_at TIMESTAMPTZ DEFAULT now(), updated_by TEXT DEFAULT current_user,
  PRIMARY KEY (id, week_start_date),
  UNIQUE (schedule_id, student_id, week_start_date)
) PARTITION BY LIST (week_start_date);

DO $$
DECLARE
  w_date DATE := '2025-09-08';
BEGIN
  -- Автоматически создаем 20 партиций для каждой недели семестра
  FOR i IN 1..20 LOOP
    EXECUTE format(
      'CREATE TABLE attendance_w%s PARTITION OF attendance FOR VALUES IN (%L)',
      i, w_date
    );
    w_date := w_date + 7;
  END LOOP;
  
  -- Создаем дефолтную партицию-ловушку. Если генератор выдаст случайную дату
  -- вне семестра, база не упадет, а аккуратно сложит данные сюда.
  EXECUTE 'CREATE TABLE attendance_default PARTITION OF attendance DEFAULT';
END $$;

-- индексы для ускорения поиска
CREATE INDEX ON attendance (student_id);
CREATE INDEX ON student (group_id);
CREATE INDEX ON schedule (group_id, scheduled_date);
CREATE INDEX ON schedule (lecture_id);
CREATE INDEX ON student_course (course_id);

-- вешаем триггеры аудита на обновленный список таблиц
DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['university','institute','department','specialty','department_specialty','student_group',
    'student','student_course','lecture_course','lecture','lecture_material','schedule','attendance'] LOOP
    EXECUTE format('CREATE TRIGGER trg_audit BEFORE INSERT OR UPDATE ON %I
                    FOR EACH ROW EXECUTE FUNCTION set_audit()', t);
  END LOOP;
END $$;

-- выдача прав
GRANT INSERT, SELECT, UPDATE, TRUNCATE ON ALL TABLES IN SCHEMA public TO app_loader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO app_lab;
