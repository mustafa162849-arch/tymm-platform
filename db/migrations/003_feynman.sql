-- Feynman "bana öğret" oturumları ve öğretim kartları (başarılı oturumlar).
CREATE TABLE feynman_session (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  node_id uuid NOT NULL REFERENCES curriculum_node(id) ON DELETE RESTRICT,
  status text NOT NULL DEFAULT 'acik' CHECK (status IN ('acik','tamamlandi','terk')),
  turns jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(turns) = 'array'),
  assessment jsonb,
  score numeric(4,3) CHECK (score BETWEEN 0 AND 1),
  passed boolean,
  mastery_bonus double precision NOT NULL DEFAULT 0 CHECK (mastery_bonus >= 0 AND mastery_bonus <= 1),
  active_ms int NOT NULL DEFAULT 0 CHECK (active_ms >= 0),
  reasons jsonb NOT NULL DEFAULT '[]',
  started_at timestamptz NOT NULL,
  completed_at timestamptz,
  CHECK (status <> 'tamamlandi' OR (completed_at IS NOT NULL AND score IS NOT NULL AND passed IS NOT NULL)),
  CHECK (mastery_bonus = 0 OR passed)
);
CREATE INDEX feynman_learner_started ON feynman_session (learner_id, started_at DESC);
CREATE INDEX feynman_cards ON feynman_session (learner_id, node_id) WHERE passed;

ALTER TABLE feynman_session ENABLE ROW LEVEL SECURITY;
ALTER TABLE feynman_session FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON feynman_session
  USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());
