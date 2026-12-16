-- Süreli deneme sınavı ve konu testi. Cevaplanan sorular bitişte attempt tablosuna context='deneme' ile yazılır.
CREATE TABLE exam_session (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  kind text NOT NULL CHECK (kind IN ('lgs','konu','yanlis')),
  status text NOT NULL DEFAULT 'devam' CHECK (status IN ('devam','tamamlandi','iptal')),
  state jsonb NOT NULL CHECK (jsonb_typeof(state) = 'object'),
  started_at timestamptz NOT NULL,
  completed_at timestamptz,
  CHECK ((status = 'devam') = (completed_at IS NULL))
);
CREATE INDEX exam_learner_started ON exam_session (learner_id, started_at DESC);
-- Aynı anda tek açık sınav
CREATE UNIQUE INDEX exam_one_open ON exam_session (learner_id) WHERE status = 'devam';

ALTER TABLE exam_session ENABLE ROW LEVEL SECURITY;
ALTER TABLE exam_session FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON exam_session
  USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());

-- Ustalık geçmişine deneme kaynağı
ALTER TABLE mastery_event DROP CONSTRAINT mastery_event_source_check;
ALTER TABLE mastery_event ADD CONSTRAINT mastery_event_source_check
  CHECK (source IN ('calisma','tani','feynman','deneme'));
