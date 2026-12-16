-- Veli ve öğretmen panelleri: ustalık geçmişi, sınıflar, ödevler.

-- Ustalık geçmişi (yalnız ekleme): haftalık değişim ve "geçen hafta" görünümü buradan hesaplanır.
CREATE TABLE mastery_event (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  node_id uuid NOT NULL REFERENCES curriculum_node(id) ON DELETE RESTRICT,
  p_after double precision NOT NULL CHECK (p_after BETWEEN 0 AND 1),
  source text NOT NULL CHECK (source IN ('calisma','tani','feynman')),
  at timestamptz NOT NULL
);
CREATE INDEX mastery_event_learner_at ON mastery_event (learner_id, at DESC);

CREATE TABLE classroom (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  name text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
  teacher_name text NOT NULL CHECK (length(teacher_name) BETWEEN 1 AND 80),
  grade int NOT NULL CHECK (grade BETWEEN 1 AND 12),
  created_at timestamptz NOT NULL
);

CREATE TABLE classroom_member (
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  classroom_id uuid NOT NULL REFERENCES classroom(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  joined_at timestamptz NOT NULL,
  PRIMARY KEY (classroom_id, learner_id)
);

CREATE TABLE assignment (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  classroom_id uuid NOT NULL REFERENCES classroom(id) ON DELETE RESTRICT,
  node_id uuid NOT NULL REFERENCES curriculum_node(id) ON DELETE RESTRICT,
  item_keys text[] NOT NULL CHECK (cardinality(item_keys) BETWEEN 1 AND 20),
  due date NOT NULL,
  reason text NOT NULL,
  created_at timestamptz NOT NULL,
  CHECK (due >= created_at::date)
);
CREATE INDEX assignment_classroom ON assignment (classroom_id, created_at DESC);

CREATE TABLE assignment_target (
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  assignment_id uuid NOT NULL REFERENCES assignment(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  PRIMARY KEY (assignment_id, learner_id)
);
CREATE INDEX assignment_target_learner ON assignment_target (learner_id);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['mastery_event','classroom','classroom_member','assignment','assignment_target'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_tenant()) '
                   'WITH CHECK (tenant_id = current_tenant())', t);
  END LOOP;
END $$;
