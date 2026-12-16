# TYMM platform

Çekirdek: program grafı, matematik doğrulama kapısı (SymPy + Z3), yanılgı tabanlı soru üretimi, inceleme motoru,
insan imzalı yayın durum makinesi, öğrenci döngüsü (BKT, aralıklı tekrar, günlük plan, bildirim),
PostgreSQL deposu (RLS ile kiracı izolasyonu, 18 yaş altı veli onayı, imzasız yayın engeli) ve
sağlayıcıdan bağımsız soru yazar (YZ) katmanı.

## Geliştirme
```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
make check                       # ruff + mypy --strict + pytest
# PostgreSQL testleri (yoksa atlanır):
TYMM_PG_ADMIN_DSN="host=localhost user=postgres password=... dbname=postgres" .venv/bin/pytest -q
```
CI (GitHub Actions) her push/PR'da ruff, mypy ve `postgres:16` servisiyle tüm testleri çalıştırır.

> Canlıya alma için: [DEPLOY.md](DEPLOY.md) (Docker Compose, tek komut).

## PostgreSQL ile çalıştırma
```bash
# 1) Uygulama rolü (süper kullanıcı/BYPASSRLS OLMAMALI; aksi hâlde API başlamaz)
psql -c "CREATE ROLE tymm_app LOGIN PASSWORD '...'"
# 2) Göçler + en az yetki, 3) program grafı + kiracı
python -m tymm.db migrate --dsn "$ADMIN_DSN" --app-role tymm_app   # her göçten sonra --app-role ile yetkiler yenilenir
python -m tymm.db seed    --dsn "$ADMIN_DSN" --tenant-name pilot      # kiracı UUID'sini yazdırır
# 4) API
TYMM_DATABASE_URL="host=... user=tymm_app password=... dbname=..." TYMM_TENANT_ID=<uuid> \
TYMM_EDITOR_KEY=<gizli> python -c "import uvicorn; from tymm.api import create_app; uvicorn.run(create_app())"
```
`TYMM_DATABASE_URL` yoksa bellek içi depo kullanılır (uyarı loglanır, veri kalıcı değildir).

| Değişken | Anlam |
|---|---|
| `TYMM_DATABASE_URL`, `TYMM_TENANT_ID`, `TYMM_DB_POOL_MAX` | PostgreSQL deposu |
| `TYMM_EDITOR_KEY` | Editör uçları anahtarı (boşsa editör uçları her zaman 401) |
| `TYMM_WEB_DIR` | Derlenmiş ön yüz klasörü (`web/dist`); verilirse `/app` altında sunulur |
| `TYMM_PUBLIC_URL`, `TYMM_SMTP_HOST/PORT/USER/PASSWORD/FROM` | E-posta bağlantı adresi ve SMTP (yoksa bağlantılar loga yazılır) |
| `TYMM_AUTH` | `required` (varsayılan) veya `off` (yalnız geliştirme/eski anahtar modu) |
| `TYMM_AUTH_SECRET` | Oturum/kod imza anahtarı (≥16 bayt, rastgele). Yoksa süreç başına rastgele üretilir: yeniden başlatınca herkes çıkış yapar |
| `TYMM_TEACHER_INVITE` | Öğretmen kaydı davet kodu (boşsa öğretmen kaydı kapalı) |
| `TYMM_TEACHER_KEY` | Yalnız `TYMM_AUTH=off` iken sınıf uçları için `X-Teacher-Key` |
| `TYMM_AUTHOR` | `mock` (varsayılan, çevrimdışı) veya `anthropic` |
| `ANTHROPIC_API_KEY`, `TYMM_AUTHOR_MODEL` | `anthropic` yazar için; model varsayılanı `claude-opus-5-5` |

## Veri garantileri
- Göçler sıralı, sağlama toplamlı (uygulanmış dosya değişirse durur), danışma kilidiyle tek uygulayıcı.
- Her istek tek işlem; `app.tenant_id` işlem yereldir, RLS kiracıları ayırır.
- İmza/geçiş/cevap/bildirim satır kilidiyle yazılır: eşzamanlı isteklerde kayıp güncelleme yok (testli).
- Yayın kapısı ve veli onayı hem uygulamada hem veritabanı tetikleyicisinde denetlenir.
- Aynı soru yeniden üretilirse mevcut kayıt döner; yayındaki sorunun durumu sıfırlanamaz.
- Günlük bildirim limiti gün bazında sayılır (veritabanından), süreç yeniden başlasa da korunur.

## YZ soru yazar
`POST /editor/items/ai {"node_id", "seed", "context"}`: yazar taslak üretir, taslak doğrulama ve inceleme
kapılarından geçer; reddedilirse bulgularla en çok 3 tur yeniden yazdırılır. Yayın yine editör + alan uzmanı
imzası ister. Sağlayıcı arızası 502, kapıları geçemeyen taslak 422 döner.

## Feynman "bana öğret" modu
`POST /learners/{id}/feynman {"node_id"}` oturumu açar (YZ, iki yaş küçük meraklı arkadaş rolünde);
`POST .../feynman/{sid}/turns {"text","duration_ms"}` anlatımı ekler. Değerlendirici (`feynman.RuleEvaluator`):
- Rubrikteki ana fikirler (eksik), önkoşul bağları, yanılgı izleri (olumsuzlama ayrılır: "paydaları toplamayız").
- Metindeki sayısal örnekler kesin aritmetikle doğrulanır; yanlış sonuç yanılgı kataloğundaki bir kuralın
  ürettiği değerse yanılgı olarak adlandırılır (örn. 1/2+1/3=2/5 -> M_FRAC_ADD_PARTS), değilse hesap hatası.
- Dört eksen: kavram doğruluğu, örnek kullanımı, önkoşul bağlantısı, sade dil. En çok 2 meraklı soru, 3 tur.
- Geçen anlatım öğretim kartı olur (`GET .../teaching-cards`); ustalık >= 0,6 ise ustalığa "öğretti" ağırlığı
  eklenir (tek işlemde, eşzamanlı turlarda bir kez). Günlük plan, ustalığı kurulmuş ve öğretilmemiş düğüm için
  Feynman görevi önerir.
- Rubrikler yalnız tohum düğümler için var ve ÖRNEK içeriktir; model tabanlı değerlendirici aynı
  `FeynmanEvaluator` arayüzüyle, Türkçe eval setiyle doğrulandıktan sonra eklenecek. Ses girişi yok.

## Tanılama ve önkoşul geri izleme
`POST /learners/{id}/diagnostics` sınıf düzeyindeki ÖÇ'leri önkoşul merkeziliğine göre sıralar ve ilk soruyu
verir; `POST .../answers` cevabı alıp sonraki soruyu ya da sonucu döner; `POST .../pause` duraklatır.
- Tanılamada öğrenme geçişi yok (transit=0), şans olasılığı şık sayısından. En az 2 madde sonrası p > 0,85
  "biliyor", p < 0,25 "bilmiyor" ("burada yeni bir başlangıç yapacağız"), 4 maddede karar yoksa "kararlı değil".
  Toplam en çok 25 madde / 25 dakika. Aynı oturumda madde tekrar sunulmaz, aynı anda tek açık oturum.
- "Bilmiyor" çıkan ÖÇ'nün ağırlığı >= 0,3 önkoşulları kuyruğun önüne alınır (en çok 3 sınıf geri).
- Cevaplar `attempt` (context='tani') ve yanılgılı olanlar hata defterine yazılır; tamamlanınca ölçülen ÖÇ'lerin
  başlangıç ustalığı kaydedilir. Sonuçta yanılgı profili ve her eksik ÖÇ için öğrenme yolu döner
  (`GET .../learning-path?target=`).
- IRT/Fisher bilgisiyle madde seçimi kalibrasyon verisi gelince (Faz 5); şimdilik sunulmamış ilk madde.

## 7/24 SOS: Sokratik YZ -> nöbetçi öğretmen
Öğrenci: `POST /learners/{id}/sos {"text"}` (veya `image_base64`, OCR sağlayıcısı yapılandırılmışsa),
`.../hint`, `.../step {"text"}`, `.../escalate`, `.../board`, `.../close {"rewrite"}`, `.../rate {"stars"}`.
Öğretmen (personel anahtarı = editör anahtarı, gerçek kimlik Faz 2): `POST /tutors`, `.../presence`,
`GET /tutors/{id}/sessions`, `.../sessions/{sid}/board`, `.../finish`; `GET /sos/metrics`.
- Problem metinden okunur (a·x ± b = c, a/b + c/d); okunamazsa dürüstçe öğretmene yönlendirir.
- 3 seviyeli ipucu (ne veriliyor/isteniyor -> sonraki adım -> daha somut adım). Her ipucunun ara adımı SymPy ile
  özgün probleme denk olmalı ve cevap değeri ipucunda geçmemeli; ikisinden biri tutmazsa ipucu verilmez.
- Öğrencinin yazdığı adım denetlenir: doğru yönde / çözüldü / denk değil; yanlış adım bir yanılgı kuralının
  ürettiği sonuçsa adlandırılır ve oturum kapanınca hata defterine yazılır. Kapanışta ikiz soru önerilir.
- Eşleştirme: çevrimiçi, kapasitesi boş, ders uyumlu öğretmenler içinde puanı yüksek ve yükü az olan; kuyruk
  FIFO; öğretmen boşalınca/çevrimiçi olunca otomatik atama. Bekleme 2 dk'yı aşacaksa dürüst tahmin.
  Eşleştirme kiracı başına seri işlemle yapılır (eşzamanlı isteklerde çift atama yok, testli).
- Ses/WebRTC odası `RealtimeProvider` arayüzünün arkasında; şu an sahte oda kimliği (`MockRealtime`). Paylaşılan
  tahta şimdilik metin notları. OCR varsayılan kapalı (`NoOcr`).

## Veli ve öğretmen panelleri
Veli: `POST /learners/{id}/guardian-approval` artık `veli_id` döndürür (eşgüçlü). `GET /guardians/{veli}/children`,
`GET /guardians/{veli}/children/{öğrenci}/weekly`. Bağlı olmayan öğrenci için 404 (varlık sızdırılmaz).
- Haftalık rapor: çalışılan gün, **etkin süre** (olay başına üst sınır: soru 5 dk, Feynman 20 dk, SOS 30 dk; ekranı
  açık bırakmak süreyi şişirmez), geçen haftayla süre farkı, konu konu ustalık etiketi (Henüz başlamadı / Öğreniyor /
  Ustalaştı / Tekrar zamanı) ve **haftalık ustalık değişimi** (`mastery_event` geçmişinden; yalnız ekleme, uygulama
  rolü güncelleyemez).
- Her kart bir eylemle gelir (tekrar, takdir, hata defteri, düzen, verimli saat). Verimli saat en az 8 cevap ve dilim
  başına 4 cevap yoksa önerilmez. Dil kuralı testli: "yetersiz/başarısız/zayıf" yok, başka çocukla kıyas yok.
Öğretmen (`X-Teacher-Key`): `POST /classrooms`, `POST /classrooms/{id}/members` (hepsi ya da hiçbiri, eşgüçlü,
en fazla 60), `GET .../heatmap[?nodes=a,b]` (öğrenci × kazanım; ustalık + unutma riski; satırlar ada göre, başarıya göre
değil), `GET .../misconceptions` (sınıfta en yaygın 3 açık yanılgı + "yarın 5 dakikalık ısınma" önerisi),
`POST .../assignments {"node_id","due","n_items"}` (tek tık: o kazanımda ustalığı %80 altındaki öğrencilere yayındaki
sorular; `learner_ids` ile elle seçim), `GET .../assignments` (öğrenci başına ilerleme: başlamadı/devam/tamamlandı/gecikti).
Öğrenci: `GET /learners/{id}/assignments`; `next-item` bekleyen ödev sorusunu önce verir (`kaynak: odev`).

## Öğrenci ön yüzü (`web/`)
React 19 + TypeScript (strict) + Vite; mobil öncelikli, açık/koyu tema, klavye ve ekran okuyucu uyumlu.
```bash
cd web && npm ci && npm run build          # web/dist
TYMM_WEB_DIR=web/dist TYMM_AUTH_SECRET=$(openssl rand -hex 24) TYMM_TEACHER_INVITE=<kod> python -c "import uvicorn; from tymm.api import create_app; uvicorn.run(create_app())"
# http://127.0.0.1:8000/app/        geliştirme: npm run dev (API'ye vekil)
```
Ekranlar: giriş/kayıt (öğrenci, veli, öğretmen), veli onayı kapısı (kod), veli haftalık raporu, öğretmen paneli (sınıf, ısı haritası, ödev), Bugün (plan + öğretmen ödevi), soru çözme (geri bildirimde yanılgı adı, 1-6/A-F
tuşları, çift tıklamaya karşı kilit), tanılama (ara ver/sürdür, sayfa yenilense de kaldığı yerden), Bana öğret
(hata olursa yazılan metin korunur), SOS (ipucu, adım denetimi, öğretmene bağlan, yoklama), İlerleme (konu haritası).
Güvenlik: `/app` yanıtlarına CSP (`script-src 'self'`, satır içi betik yok), `X-Frame-Options: DENY`,
`nosniff`. Doğrulama: `npm run typecheck`, `npm test` (vitest), `npm run e2e` (Playwright, telefon + masaüstü,
bellek içi sunucu `scripts/e2e_server.py`). CI'da ayrı `web` işi.

## Kimlik ve yetki
E-posta doğrulama (`/auth/verify-email[/send]`; veli doğrulanmadan çocuk bağlayamaz), parola sıfırlama
(`/auth/password-reset/request|confirm`: tek kullanımlık, 1 saat, hesap var/yok sızdırmaz, istek sınırlı) ve
`POST /auth/logout-all`. Parola değişince veya çıkış-hepsi çağrılınca hesabın `auth_epoch` değeri artar; eski oturum
ve sıfırlama jetonları anında düşer (her istekte hesap kaydıyla karşılaştırılır).
`POST /auth/register {role: ogrenci|veli|ogretmen, email, password, name, grade?, birth_year?, invite?}`,
`POST /auth/login`, `GET /auth/me`. Yanıt `Authorization: Bearer <jeton>` olarak kullanılır (12 saat).
- Parola scrypt ile saklanır (en az 10 karakter, kolay tahmin edilenler reddedilir); bilinmeyen e-postada da aynı
  maliyet ödenir, hata mesajı iki durumda aynıdır; e-posta başına 5 hatalı denemeden sonra 15 dk kilit (süreç içi).
- Rol kuralları tek yerde, **varsayılan ret**: `/learners/{id}` yalnız o öğrenciye, `/guardians/{id}` yalnız o veliye,
  `/classrooms` yalnız öğretmene. Testte her uç anonim çağrılıp 401 beklenir; yeni uç yetkisiz kalamaz.
- 18 yaş altı öğrenci veli bağlanana kadar veri işleyemez. Öğrenci `GET /learners/{id}/guardian-code` ile 7 günlük
  imzalı kodu alır; veli kayıt olup `POST /guardians/{id}/link {code}` ile bağlanır ve onay verir (ikinci veli
  eklenebilir; onay yöntemi `baglanti_kodu` olarak kayda geçer). Oturum jetonu kod yerine geçmez (amaç alanı).
- Sınıflar öğretmene aittir: başkasının sınıfı 404. Öğrenci `GET /classrooms/{id}/join-code` kodunu öğretmenden alıp
  `POST /learners/{id}/classrooms/join` ile kendisi katılır (UUID bilen biri onsuz öğrenci ekleyemez).
- Editör/nöbetçi öğretmen/SOS metrikleri hâlâ ayrı `X-Editor-Key` ile korunur (personel hesabı yok).
- `TYMM_AUTH=off`: eski beyan tabanlı uçlar (`POST /learners`, `/guardian-approval`, `X-Teacher-Key`) açılır.

## Henüz OLMAYANLAR
- Program grafı ÖRNEK tohumdur (`seed.py`); resmî TYMM metni ve uzman doğrulaması gerekir.
- Veli kimliği e-posta doğrulaması + bağlantı koduyla kurulur; resmî veli doğrulaması (e-Devlet vb.) yok.
  Editör imzacı kimliği hâlâ serbest metin.
- Kiracı süreç başına sabittir (`TYMM_TENANT_ID`); istek başına kiracı kimlik doğrulamayla gelecek.
- Sınır kuralları (`boundary_rule`) hâlâ koddan okunur; tablo dolduruluyor değil.
- Canlı ders, deneme, ödeme, video, IRT, program diff: sonraki fazlar.

## Animasyonlu ders videosu (içerik fabrikası)

`python -m tymm.video build content/videos/tek-adimli-denklem.json --out cikti/` — senaryo (JSON) → **matematik kapısı**
(ardışık denklemler SymPy ile denk değilse video üretilmez) → seslendirme → görüntü → mp4 + WebVTT altyazı.
- Görüntü: Manim kuruluysa hareketli sahne (`pip install manim`), değilse ffmpeg ile slayt (her zaman çalışır).
- Ses: `TYMM_TTS_CMD="espeak-ng -v tr -f {text_file} -w {out}"` (veya piper); yoksa sessiz ses. Süreler sesin gerçek süresinden gelir.
- `--check-only` yalnız senaryo ve matematiği doğrular. Çıktılar içerik editöründen yayına alınır (render sunucuda çalışmaz).
