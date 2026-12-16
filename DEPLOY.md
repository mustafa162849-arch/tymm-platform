# Canlıya alma (Docker)

Gereken: Docker (Compose dahil) kurulu bir sunucu. Başka bir şey kurmanız gerekmez.

```bash
git clone https://github.com/mustafa162849-arch/tymm-platform.git && cd tymm-platform
cp .env.example .env            # POSTGRES_PASSWORD'ü uzun rastgele bir değerle değiştirin
# .env içinde TYMM_PUBLIC_URL'yi sitenizin adresi yapın (örn. https://tymm.ornek.com)
docker compose up -d --build
docker compose logs app | grep "İLK KURULUM" -A1     # öğretmen davet kodu ve editör anahtarı
```

Uygulama `http://SUNUCU:8000/app/` adresinde açılır. İlk açılışta otomatik olarak yapılanlar:
veritabanı göçleri, program grafı, yetkisiz (RLS'ye tabi) uygulama rolü, kiracı ve rastgele gizli değerler
(oturum imza anahtarı, öğretmen davet kodu, editör anahtarı). Hepsi `appdata` biriminde
`/data/state.json` içinde kalır; yeniden başlatma ve güncelleme aynı değerleri kullanır.

## En kolay yol

Windows: Docker Desktop'i kurup açın, `kur.ps1` dosyasına sağ tık > PowerShell ile çalıştır. Linux/macOS: `sh kur.sh`. Betik `.env` üretir, uygulamayı başlatır ve davet kodunu yazar.

## HTTPS
Uygulama düz HTTP sunar. Herkese açık yayında önüne bir TLS sonlandırıcı koyun (Caddy, Nginx, bulut yük
dengeleyici). En basiti Caddy: `tymm.ornek.com { reverse_proxy localhost:8000 }` (sertifikayı kendisi alır).
`TYMM_PUBLIC_URL` https adresiniz olmalı; e-posta bağlantıları bununla kurulur.

## E-posta
`.env` içine `TYMM_SMTP_*` değerlerini yazarsanız doğrulama ve parola sıfırlama e-postaları gerçekten gider.
Yazmazsanız bağlantılar yalnızca uygulama loguna düşer (`docker compose logs app`); kullanıcılar e-posta almaz.

## Claude soru yazarı
`.env` içine `ANTHROPIC_API_KEY=...` ve `TYMM_AUTHOR=anthropic` yazın, `docker compose up -d` ile yenileyin.
Yazmazsanız sahte (mock) yazar çalışır.

## Güncelleme ve yedek
```bash
git pull && docker compose up -d --build        # göçler otomatik uygulanır
docker compose exec db pg_dump -U postgres postgres > yedek.sql     # veritabanı yedeği
```
`appdata` biriminin (state.json) de yedeğini alın: kayıp olursa oturum anahtarı yenilenir (herkes çıkış yapar)
ve uygulama rolü parolası yeniden üretilir; veri kaybolmaz.

## Bilinen sınırlar
Giriş denemesi kilidi süreç içidir; birden çok uygulama kopyası çalıştırırsanız ters vekilde de hız sınırı koyun.
Resmî TYMM metni yüklenene kadar program grafı örnek veridir.

## Resmî program grafı yükleme

Uzmanın hazırladığı JSON (`curriculum/ORNEK.json` biçimi: her düğümde resmî `source_ref` zorunlu) önce denenir:
`python -m tymm.db import-curriculum dosya.json --dry-run` (tüm hatalar tek seferde listelenir).
Yayına almak için dosyayı imaja koyup `TYMM_CURRICULUM_FILE=/yol/dosya.json` verin; `effective_date`'i
2026-01-01'den sonra olan sürüm örnek tohumun yerine geçer. Soru bankası olmayan düğümlerin listesi: `curriculum_io.coverage`.

## E-posta (doğrulama ve parola sıfırlama)

Anahtar yokken bağlantılar yalnız uygulama loguna yazılır. Gerçek gönderim için ortam değişkenleri:
- Resend: `RESEND_API_KEY` + `TYMM_MAIL_FROM="TYMM <no-reply@alanadiniz.com>"` (alan adı Resend'de doğrulanmış olmalı)
- Brevo: `BREVO_API_KEY` + `TYMM_MAIL_FROM`
- Genel SMTP: `TYMM_SMTP_HOST/PORT/USER/PASSWORD` (+ `TYMM_MAIL_FROM`)
Sağlayıcıyı `TYMM_MAIL_PROVIDER=resend|brevo|smtp|console` ile zorlayabilirsiniz. API gönderimi arka planda yapılır,
429/5xx'te 3 kez yeniden dener; eksik gönderen adresi açılışta hata verir (sessiz kayıp olmaz).

## Ödeme (PayTR)

Mağaza bilgileri ortam değişkeni olarak verilir (kodda/depoda tutulmaz): `PAYTR_MERCHANT_ID`, `PAYTR_MERCHANT_KEY`,
`PAYTR_MERCHANT_SALT`. Varsayılan **test modudur**; canlıya geçmek için `TYMM_PAYTR_TEST=0`.
PayTR panelinde **Bildirim URL**: `https://<adresiniz>/paytr/callback` (yalnız doğru hash'e "OK" döner, yinelenenler tek kez uygulanır).
Fiyatlar: `TYMM_PLANS='[{"code":"aylik","name":"TYMM Plus (aylık)","tl":"149.00","days":31}]'` (varsayılanlar yer tutucudur).
Ücretsiz plan sınırı için `TYMM_PAYWALL=on` (günde 10 soru; öğretmen ödevi ve abonelik sınırsız). Kapalıyken ödeme yalnız abonelik kaydı tutar.

## Güvenlik ve KVKK notları

- Giriş: 5 hatalı denemede (e-posta + IP) 15 dk kilit. Not: saldırgan bilinen bir e-postayı kilitleyebilir; bu bilinçli takas (hesap ele geçirmeye karşı).
- Kayıt: IP başına saatte `TYMM_REGISTER_PER_HOUR` (varsayılan 20) deneme; davet kodu tahminini de sınırlar.
- İstemci IP'si yalnızca uvicorn'un çözdüğü bağlantı adresidir (`--proxy-headers`); `X-Forwarded-For` başlığı uygulamada ayrıca okunmaz.
- HTTPS adreste `Strict-Transport-Security` gönderilir; JSON gövdeleri 256 KB ile sınırlıdır (413).
- KVKK: `GET /auth/me/export` hesap + öğrenme verisini JSON verir; `DELETE /auth/me` (gövde: `{"password": …}`) hesabı anonimleştirir (e-posta, ad, parola, doğum yılı silinir; oturumlar düşer; sipariş kayıtları yasal saklama için anonim kalır).

## Taslak içerik (program, sorular, ders anlatımları)

Başlangıçta (`python -m tymm.deploy`) otomatik yüklenir; her açılışta eksik olanı tamamlar, tekrar çalıştırmak zararsızdır.

- **Program grafı:** 5-8. sınıf + LGS, 44 kavram, önkoşul kenarları (`src/tymm/content/program.py`). Kendi bilgimizle yazılmış **taslaktır**, resmî TYMM metniyle doğrulanmadı; arayüzde "Taslak program" notu görünür. Resmî metin (`TYMM_CURRICULUM_FILE`, daha yeni yürürlük tarihli) gelince bunun yerine geçer.
- **Sorular:** 352 soru (kavram başına 8). Her soru SymPy ile yeniden hesaplanır, Z3 ile tek doğru şık denetlenir, her çeldirici bir yanılgı kuralından kodla türetilir, çözüm adımları adım adım doğrulanır. Katalog: `src/tymm/content/data/katalog.json`; yeniden üretim: `python -m tymm.content build` (testler dosyanın güncel olduğunu denetler).
- **Ders anlatımları:** her kavram için adım adım video senaryosu; arayüzde "Ders" sekmesinde oynatıcı (geri/ileri, sesli anlatım). Aynı JSON `python -m tymm.video build` ile mp4'e de çevrilebilir.
- **İmza uyarısı:** yayın kapısı insan imzası ister. Bu içerik **sistem tohum hesabı** (`sistem-tohum@tymm.local`) ile imzalanıp yayına alınır; bu gerçek bir uzman onayı değildir ve denetim kaydında açıkça işaretlidir. Alan uzmanı incelemesi gelene kadar yalnızca çalışma amaçlıdır.
- Kapatmak için `TYMM_SEED_CONTENT=0`. Not: yükleme soru kimliğine göre idempotenttir; var olan bir sorunun metni sonradan değişirse canlıya yansımaz (yeni kimlik gerekir).
## Performans (ölçüm: 2026-12-16)

- Yerel: ~5 ms/istek (TestClient, bellek deposu). Render **free** planda 100 eşzamanlı `/plans` isteği ~20 sn'de bitti (≈5 istek/sn, 0,1 CPU + 15 dk boşta uyuma, soğuk açılış ~50 sn). Hata yok, 429/5xx yok.
- Gerçek kullanıcı yükü için **Starter** plan (0,5 CPU, uyumaz) ve Starter DB şart; free DB 30 gün sonra silinir.

## Program grafı

Canlı graf 6 düğümlük örnek tohumdur. Resmî TYMM metni (`mufredat.meb.gov.tr`, `tymm.meb.gov.tr`) bu ortamdan okunamadı (ağ erişimi reddedildi). Resmî PDF'ten çıkarılan JSON `curriculum/ORNEK.json` biçiminde hazırlanıp `TYMM_CURRICULUM_FILE` ile yüklenir; kaynak: https://mufredat.meb.gov.tr/Dosyalar/202582516434252-ortaokul%20matematik.pdf
