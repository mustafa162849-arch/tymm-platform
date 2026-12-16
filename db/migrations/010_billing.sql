-- Abonelik: siparişler (PayTR) ve öğrenci başına erişim hakkı.
CREATE TABLE payment_order (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  merchant_oid text NOT NULL UNIQUE CHECK (merchant_oid ~ '^[A-Za-z0-9]{8,64}$'),
  buyer_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  plan_code text NOT NULL,
  amount_kurus int NOT NULL CHECK (amount_kurus > 0),
  status text NOT NULL DEFAULT 'bekliyor' CHECK (status IN ('bekliyor','odendi','basarisiz')),
  test_mode boolean NOT NULL,
  failed_reason text,
  created_at timestamptz NOT NULL,
  settled_at timestamptz
);
CREATE INDEX payment_order_buyer ON payment_order (buyer_id, created_at DESC);

CREATE TABLE entitlement (
  tenant_id uuid NOT NULL REFERENCES tenant(id) ON DELETE RESTRICT,
  learner_id uuid NOT NULL REFERENCES account(id) ON DELETE RESTRICT,
  valid_until timestamptz NOT NULL,
  PRIMARY KEY (learner_id)
);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['payment_order','entitlement'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_tenant()) '
                   'WITH CHECK (tenant_id = current_tenant())', t);
  END LOOP;
END $$;
