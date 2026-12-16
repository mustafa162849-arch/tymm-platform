-- API'nin PostgreSQL'e bağlanması için eklemeler.
-- content_key: üreticinin deterministik soru kimliği (şablon+parametre). Aynı soru iki kez üretilirse
-- mevcut kayıt döner; yayındaki bir sorunun durumu yeniden üretimle sıfırlanamaz.
ALTER TABLE item ADD COLUMN content_key text;
CREATE UNIQUE INDEX item_tenant_content_key ON item (tenant_id, content_key) WHERE content_key IS NOT NULL;

-- Sık sorgu yolları
CREATE INDEX item_tenant_status ON item (tenant_id, status);
CREATE INDEX item_version_item ON item_version (item_id, version_no DESC);
CREATE INDEX human_decision_version ON human_decision (item_version_id, at);
CREATE INDEX error_notebook_learner_open ON error_notebook_entry (learner_id) WHERE status = 'acik';
CREATE INDEX notification_account_sent ON notification (account_id, sent_at);
CREATE INDEX guardian_link_student ON guardian_link (student_id) WHERE approval_status = 'onayli';
CREATE INDEX audit_log_object ON audit_log (object_type, object_id, id);

-- BKT olasılığı her cevapta yeniden kullanılır; 4 haneye yuvarlamak güncellemeler boyunca sapma biriktirir.
ALTER TABLE mastery_state ALTER COLUMN p_known TYPE double precision;
