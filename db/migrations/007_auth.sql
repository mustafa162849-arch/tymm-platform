-- Gerçek kimlik: sınıf sahibi öğretmen hesabıdır; e-posta tenant içinde küçük harfle tekil olmalı.
ALTER TABLE classroom ADD COLUMN owner_id uuid REFERENCES account(id) ON DELETE RESTRICT;
CREATE INDEX classroom_owner ON classroom (owner_id);
CREATE UNIQUE INDEX account_email_lower ON account (tenant_id, lower(email)) WHERE email IS NOT NULL;
