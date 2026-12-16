-- 7/24 SOS: nöbetçi öğretmen profilleri ve oturumlar.
CREATE TABLE tutor_profile (
  account_id uuid PRIMARY KEY REFERENCES account(id) ON DELETE RESTRICT,
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  subjects text[] NOT NULL DEFAULT '{matematik}',
  online boolean NOT NULL DEFAULT false,
  capacity int NOT NULL DEFAULT 1 CHECK (capacity BETWEEN 1 AND 5),
  rating_sum double precision NOT NULL DEFAULT 0 CHECK (rating_sum >= 0),
  rating_count int NOT NULL DEFAULT 0 CHECK (rating_count >= 0),
  CHECK (rating_sum <= 5 * rating_count)
);

CREATE TABLE sos_session (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  node_id uuid REFERENCES curriculum_node(id) ON DELETE RESTRICT,
  tutor_id uuid REFERENCES account(id) ON DELETE RESTRICT,
  status text NOT NULL CHECK (status IN ('yz','kuyrukta','ogretmende','kapandi')),
  state jsonb NOT NULL CHECK (jsonb_typeof(state) = 'object'),
  created_at timestamptz NOT NULL,
  escalated_at timestamptz,
  assigned_at timestamptz,
  closed_at timestamptz,
  CHECK (status <> 'kuyrukta' OR escalated_at IS NOT NULL),
  CHECK (status <> 'ogretmende' OR (tutor_id IS NOT NULL AND assigned_at IS NOT NULL)),
  CHECK ((status = 'kapandi') = (closed_at IS NOT NULL)),
  CHECK (assigned_at IS NULL OR assigned_at >= escalated_at)
);
CREATE INDEX sos_queue ON sos_session (escalated_at) WHERE status = 'kuyrukta';
CREATE INDEX sos_tutor_active ON sos_session (tutor_id) WHERE status = 'ogretmende';
CREATE INDEX sos_learner ON sos_session (learner_id, created_at DESC);

-- Hata defteri kaydı ya bir cevaptan ya bir SOS oturumundan gelir
ALTER TABLE error_notebook_entry ALTER COLUMN attempt_id DROP NOT NULL;
ALTER TABLE error_notebook_entry ADD COLUMN sos_session_id uuid REFERENCES sos_session(id) ON DELETE RESTRICT;
ALTER TABLE error_notebook_entry ADD CONSTRAINT error_source_exactly_one
  CHECK (num_nonnulls(attempt_id, sos_session_id) = 1);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['tutor_profile','sos_session'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_tenant()) '
                   'WITH CHECK (tenant_id = current_tenant())', t);
  END LOOP;
END $$;
