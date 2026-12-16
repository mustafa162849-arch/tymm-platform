-- E-posta doğrulama ve oturum iptali: auth_epoch artırılınca eski oturum/sıfırlama jetonları geçersiz olur.
ALTER TABLE account ADD COLUMN email_verified_at timestamptz;
ALTER TABLE account ADD COLUMN auth_epoch int NOT NULL DEFAULT 0 CHECK (auth_epoch >= 0);
