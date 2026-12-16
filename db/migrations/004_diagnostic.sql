-- Uyarlanabilir tanılama oturumları. Cevaplar ayrıca attempt tablosuna context='tani' ile yazılır.
CREATE TABLE diagnostic_session (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  status text NOT NULL DEFAULT 'devam' CHECK (status IN ('devam','duraklatildi','tamamlandi')),
  state jsonb NOT NULL CHECK (jsonb_typeof(state) = 'object'),
  active_ms int NOT NULL DEFAULT 0 CHECK (active_ms >= 0),
  started_at timestamptz NOT NULL,
  completed_at timestamptz,
  CHECK ((status = 'tamamlandi') = (completed_at IS NOT NULL))
);
CREATE INDEX diagnostic_learner_started ON diagnostic_session (learner_id, started_at DESC);
-- Aynı anda tek açık tanılama
CREATE UNIQUE INDEX diagnostic_one_open ON diagnostic_session (learner_id) WHERE status <> 'tamamlandi';

ALTER TABLE diagnostic_session ENABLE ROW LEVEL SECURITY;
ALTER TABLE diagnostic_session FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON diagnostic_session
  USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());
