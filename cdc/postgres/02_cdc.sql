CREATE ROLE cdc_reader LOGIN REPLICATION PASSWORD 'cdc_pw';
GRANT CONNECT ON DATABASE practice_db TO cdc_reader;
GRANT USAGE ON SCHEMA public TO cdc_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO cdc_reader;
CREATE PUBLICATION pub FOR ALL TABLES;
ALTER PUBLICATION pub SET (publish_via_partition_root = true);
-- Old card numbers, endpoints and foreign keys are needed for deletes and moves.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['student','student_course','department_specialty','schedule','lecture','lecture_course','department','institute','student_group','attendance'] LOOP
    EXECUTE format('ALTER TABLE %I REPLICA IDENTITY FULL', t);
  END LOOP;
END $$;
-- Physical partitions also log the previous values.
DO $$
DECLARE p regclass;
BEGIN
  FOR p IN SELECT inhrelid::regclass FROM pg_inherits WHERE inhparent='attendance'::regclass LOOP
    EXECUTE format('ALTER TABLE %s REPLICA IDENTITY FULL', p);
  END LOOP;
END $$;
