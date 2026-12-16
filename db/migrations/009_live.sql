-- Canlı ders: sınıfa bağlı planlı oturumlar ve yoklama.
CREATE TABLE live_lesson (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  classroom_id uuid NOT NULL REFERENCES classroom(id) ON DELETE RESTRICT,
  title text NOT NULL CHECK (length(title) BETWEEN 1 AND 120),
  starts_at timestamptz NOT NULL,
  duration_min int NOT NULL CHECK (duration_min BETWEEN 10 AND 240),
  created_at timestamptz NOT NULL,
  cancelled_at timestamptz
);
CREATE INDEX live_lesson_classroom ON live_lesson (classroom_id, starts_at);

CREATE TABLE live_attendance (
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  lesson_id uuid NOT NULL REFERENCES live_lesson(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  joined_at timestamptz NOT NULL,
  PRIMARY KEY (lesson_id, learner_id)
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['live_lesson','live_attendance'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_tenant()) '
                   'WITH CHECK (tenant_id = current_tenant())', t);
  END LOOP;
END $$;
