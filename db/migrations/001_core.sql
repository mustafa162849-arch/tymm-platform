-- TYMM platform, Faz 1 çekirdek şema (PostgreSQL 16)
-- Kapsam: kimlik/KVKK, program grafı, içerik yaşam döngüsü, öğrenci katmanı, bildirim, denetim.
-- Faz 4'te eklenecek: canlı ders, SOS, deneme, ödeme tabloları.
-- İşlem sınırı tymm.db.migrate tarafından çizilir (dosya + kayıt tek işlemde).

CREATE TABLE tenant (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL,
  plan text NOT NULL DEFAULT 'pilot',
  data_region text NOT NULL DEFAULT 'tr',
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE account (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  email text,
  password_hash text,
  display_name text NOT NULL,
  birth_year int CHECK (birth_year BETWEEN 1900 AND 2100),
  role text NOT NULL CHECK (role IN ('ogrenci','ogretmen','veli','yazar','editor','uzman','yonetici')),
  status text NOT NULL DEFAULT 'aktif' CHECK (status IN ('aktif','beklemede','silindi')),
  deleted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, email)
);

CREATE TABLE guardian_link (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  student_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  guardian_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  approval_status text NOT NULL DEFAULT 'bekliyor' CHECK (approval_status IN ('bekliyor','onayli','reddedildi','geri_cekildi')),
  approved_at timestamptz,
  approval_method text,
  policy_version text NOT NULL,
  CHECK (student_id <> guardian_id),
  CHECK (approval_status <> 'onayli' OR approved_at IS NOT NULL),
  UNIQUE (student_id, guardian_id)
);

CREATE TABLE consent (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  account_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  kind text NOT NULL CHECK (kind IN ('veri_isleme','bildirim','veli_paylasimi','anonim_analiz')),
  policy_version text NOT NULL,
  granted boolean NOT NULL,
  at timestamptz NOT NULL DEFAULT now()
);

-- Program grafı (küresel; kiracıdan bağımsız, yalnız yönetici yazar)
CREATE TABLE curriculum_version (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_document text NOT NULL,
  effective_date date NOT NULL,
  content_hash text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE curriculum_node (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  version_id uuid NOT NULL REFERENCES curriculum_version(id) ON DELETE RESTRICT,
  code text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('sinif','tema','ogrenme_cikti','surec_bileseni','kavram','islem','beceri')),
  name text NOT NULL,
  grade int CHECK (grade BETWEEN 1 AND 12),
  source_ref text NOT NULL CHECK (length(btrim(source_ref)) > 0),
  UNIQUE (version_id, code)
);

CREATE TABLE curriculum_edge (
  from_id uuid NOT NULL REFERENCES curriculum_node(id) ON DELETE RESTRICT,
  to_id uuid NOT NULL REFERENCES curriculum_node(id) ON DELETE RESTRICT,
  kind text NOT NULL CHECK (kind IN ('onkosul','icerir','sinirlar','iliskili')),
  weight numeric(3,2) NOT NULL DEFAULT 1.0 CHECK (weight > 0 AND weight <= 1),
  PRIMARY KEY (from_id, to_id, kind),
  CHECK (from_id <> to_id)
);

CREATE TABLE boundary_rule (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  node_id uuid NOT NULL REFERENCES curriculum_node(id) ON DELETE RESTRICT,
  number_set text NOT NULL CHECK (number_set IN ('dogal','tam_sayi','kesir','rasyonel')),
  max_abs_value numeric,
  allowed_ops text[] NOT NULL DEFAULT '{}',
  forbidden_concepts text[] NOT NULL DEFAULT '{}',
  UNIQUE (node_id)
);

CREATE TABLE misconception (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code text NOT NULL UNIQUE,
  concept_node_id uuid NOT NULL REFERENCES curriculum_node(id) ON DELETE RESTRICT,
  description text NOT NULL,
  rule_name text NOT NULL,
  status text NOT NULL DEFAULT 'onayli' CHECK (status IN ('aday','onayli','reddedildi'))
);

CREATE TABLE context_item (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid REFERENCES tenant(id) ON DELETE RESTRICT,   -- NULL = küresel
  title text NOT NULL,
  source_url text NOT NULL,
  reality_status text NOT NULL CHECK (reality_status IN ('dogrulandi','dogrulanmadi')),
  age_suitability int4range NOT NULL,
  license text NOT NULL,
  last_verified date,
  CHECK (reality_status <> 'dogrulandi' OR last_verified IS NOT NULL)
);

-- İçerik yaşam döngüsü
CREATE TABLE item (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  node_id uuid NOT NULL REFERENCES curriculum_node(id) ON DELETE RESTRICT,
  status text NOT NULL DEFAULT 'taslak' CHECK (status IN
    ('taslak','otomatik_dogrulandi','yz_denetci_gecti','editor_onayli','yayinda','gozden_gecirme','arsiv')),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE item_version (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  item_id uuid NOT NULL REFERENCES item(id) ON DELETE RESTRICT,
  version_no int NOT NULL,
  stem text NOT NULL,
  answer_key int NOT NULL,
  cognitive_level text NOT NULL CHECK (cognitive_level IN ('hatirlama','uygulama','muhakeme')),
  generator text NOT NULL,                     -- 'insan' veya 'model:prompt_surumu'
  payload jsonb NOT NULL,                      -- çözümler, parametreler, doğrulama raporu
  content_hash text NOT NULL,
  UNIQUE (item_id, version_no)
);

CREATE TABLE item_option (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  item_version_id uuid NOT NULL REFERENCES item_version(id) ON DELETE RESTRICT,
  position int NOT NULL CHECK (position >= 0),
  text text NOT NULL,
  is_correct boolean NOT NULL,
  misconception_id uuid REFERENCES misconception(id) ON DELETE RESTRICT,
  UNIQUE (item_version_id, position),
  CHECK (is_correct = false OR misconception_id IS NULL)
);
-- Her sürümde tam bir doğru şık
CREATE UNIQUE INDEX one_correct_option ON item_option (item_version_id) WHERE is_correct;

CREATE TABLE review_report (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  item_version_id uuid NOT NULL REFERENCES item_version(id) ON DELETE RESTRICT,
  axis text NOT NULL,
  score numeric(4,3) NOT NULL CHECK (score BETWEEN 0 AND 1),
  findings jsonb NOT NULL DEFAULT '[]',
  decision text NOT NULL CHECK (decision IN ('kabul','kucuk_duzeltme','yeniden_yaz')),
  confidence numeric(4,3) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE human_decision (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  item_version_id uuid NOT NULL REFERENCES item_version(id) ON DELETE RESTRICT,
  reviewer_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  stage text NOT NULL CHECK (stage IN ('editor','alan_uzmani')),
  decision text NOT NULL CHECK (decision IN ('onay','red')),
  note text,
  at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE irt_param (
  item_id uuid PRIMARY KEY REFERENCES item(id) ON DELETE RESTRICT,
  a numeric NOT NULL, b numeric NOT NULL, c numeric NOT NULL CHECK (c BETWEEN 0 AND 1),
  n_responses int NOT NULL, updated_at timestamptz NOT NULL DEFAULT now()
);

-- Öğrenci katmanı
CREATE TABLE learner_profile (
  account_id uuid PRIMARY KEY REFERENCES account(id) ON DELETE RESTRICT,
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  grade int NOT NULL CHECK (grade BETWEEN 1 AND 12),
  target_exam text CHECK (target_exam IN ('lgs','yks','okul')),
  exam_date date,
  target_net numeric,
  weekly_minutes int NOT NULL DEFAULT 300 CHECK (weekly_minutes BETWEEN 0 AND 3000),
  quiet_start time NOT NULL DEFAULT '22:00',
  quiet_end time NOT NULL DEFAULT '07:00'
);

CREATE TABLE mastery_state (
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  node_id uuid NOT NULL REFERENCES curriculum_node(id) ON DELETE RESTRICT,
  p_known numeric(5,4) NOT NULL CHECK (p_known BETWEEN 0 AND 1),
  stability_days numeric NOT NULL DEFAULT 1 CHECK (stability_days > 0),
  last_review timestamptz,
  next_review timestamptz,
  PRIMARY KEY (learner_id, node_id)
);

CREATE TABLE attempt (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  item_version_id uuid NOT NULL REFERENCES item_version(id) ON DELETE RESTRICT,
  context text NOT NULL CHECK (context IN ('tani','calisma','deneme','sos','video_kontrol','tekrar')),
  chosen_option_id uuid REFERENCES item_option(id) ON DELETE RESTRICT,
  correct boolean NOT NULL,
  duration_ms int NOT NULL CHECK (duration_ms >= 0),
  hints_used int NOT NULL DEFAULT 0,
  at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX attempt_learner_at ON attempt (learner_id, at DESC);

CREATE TABLE error_notebook_entry (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  attempt_id uuid NOT NULL REFERENCES attempt(id) ON DELETE RESTRICT,
  reason text NOT NULL CHECK (reason IN ('yanilgi','hesap','sure','dikkat','bilinmiyor')),
  misconception_id uuid REFERENCES misconception(id) ON DELETE RESTRICT,
  status text NOT NULL DEFAULT 'acik' CHECK (status IN ('acik','kapandi')),
  twin_correct_days int NOT NULL DEFAULT 0 CHECK (twin_correct_days >= 0)
);

CREATE TABLE study_plan (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  version int NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (learner_id, version)
);

CREATE TABLE plan_task (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  plan_id uuid NOT NULL REFERENCES study_plan(id) ON DELETE RESTRICT,
  kind text NOT NULL CHECK (kind IN ('tekrar','hata_defteri','yeni_konu','feynman','deneme')),
  node_id uuid REFERENCES curriculum_node(id) ON DELETE RESTRICT,
  due_date date NOT NULL,
  minutes int NOT NULL CHECK (minutes > 0),
  status text NOT NULL DEFAULT 'bekliyor' CHECK (status IN ('bekliyor','yapildi','ertelendi','atlandi')),
  reason text NOT NULL
);

CREATE TABLE notification (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  account_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  trigger text NOT NULL,
  reason text NOT NULL,
  sent_at timestamptz NOT NULL,
  opened_at timestamptz,
  acted boolean NOT NULL DEFAULT false
);

CREATE TABLE audit_log (
  id bigserial PRIMARY KEY,
  tenant_id uuid,
  actor_id uuid,
  action text NOT NULL,
  object_type text NOT NULL,
  object_id text NOT NULL,
  before jsonb,
  after jsonb,
  at timestamptz NOT NULL DEFAULT now()
);

-- ---------- Bütünlük tetikleyicileri ----------

-- Denetim izi salt eklemelidir
CREATE FUNCTION audit_log_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'audit_log salt eklemelidir'; END $$;
CREATE TRIGGER audit_log_no_update BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_log_immutable();
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION audit_log_immutable();

-- Önkoşul grafında döngü olamaz
CREATE FUNCTION prereq_no_cycle() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.kind = 'onkosul' AND EXISTS (
    WITH RECURSIVE reach(id) AS (
      SELECT NEW.to_id
      UNION
      SELECT e.to_id FROM curriculum_edge e JOIN reach r ON e.from_id = r.id WHERE e.kind = 'onkosul'
    ) SELECT 1 FROM reach WHERE id = NEW.from_id
  ) THEN
    RAISE EXCEPTION 'önkoşul döngüsü: % -> %', NEW.from_id, NEW.to_id;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER curriculum_edge_no_cycle BEFORE INSERT OR UPDATE ON curriculum_edge
  FOR EACH ROW EXECUTE FUNCTION prereq_no_cycle();

-- İnsan imzası olmadan 'yayinda' olamaz
CREATE FUNCTION item_publish_requires_signature() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status = 'yayinda' AND OLD.status IS DISTINCT FROM 'yayinda' THEN
    IF NOT EXISTS (
      SELECT 1 FROM human_decision h JOIN item_version v ON v.id = h.item_version_id
      WHERE v.item_id = NEW.id AND h.stage = 'alan_uzmani' AND h.decision = 'onay'
        AND v.version_no = (SELECT max(version_no) FROM item_version WHERE item_id = NEW.id)
    ) THEN
      RAISE EXCEPTION 'alan uzmanı imzası olmadan yayına alınamaz (item %)', NEW.id;
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER item_publish_gate BEFORE UPDATE ON item
  FOR EACH ROW EXECUTE FUNCTION item_publish_requires_signature();

-- 18 yaş altı öğrenci için onaylı veli bağlantısı olmadan cevap kaydı yazılamaz
CREATE FUNCTION attempt_requires_guardian_consent() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE birth int;
BEGIN
  SELECT birth_year INTO birth FROM account WHERE id = NEW.learner_id;
  IF birth IS NOT NULL AND (extract(year FROM now())::int - birth) < 18 THEN
    IF NOT EXISTS (SELECT 1 FROM guardian_link
                   WHERE student_id = NEW.learner_id AND approval_status = 'onayli') THEN
      RAISE EXCEPTION 'veli onayı yok: 18 yaş altı öğrencinin verisi işlenemez';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER attempt_guardian_gate BEFORE INSERT ON attempt
  FOR EACH ROW EXECUTE FUNCTION attempt_requires_guardian_consent();

-- ---------- Satır düzeyi güvenlik (kiracı izolasyonu) ----------
CREATE FUNCTION current_tenant() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('app.tenant_id', true), '')::uuid $$;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['account','guardian_link','consent','item','item_version','item_option',
    'review_report','human_decision','learner_profile','mastery_state','attempt',
    'error_notebook_entry','study_plan','plan_task','notification','audit_log'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant())', t);
  END LOOP;
END $$;
