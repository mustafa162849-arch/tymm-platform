import { createHmac } from "node:crypto";
import { readFileSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";

const PW = "Guvenli-parola-42";
let seq = 0;
const uniq = (p: string) => `${p.normalize("NFD").replace(/[^a-z0-9]/gi, "").toLowerCase()}${Date.now().toString(36)}${seq++}${Math.random().toString(36).slice(2, 8)}@test.com`;  // paralel işçiler çakışmasın

function watch(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(`${m.text()} ${m.location().url}`); });
  return errors;
}

// Her test kendi hesabını açar: testler bağımsız ve paralel çalışabilir.
async function signup(page: Page, role: "Öğrenci" | "Veli" | "Öğretmen", name: string,
  opts: { email?: string; birthYear?: number; invite?: string } = {}) {
  const email = opts.email ?? uniq(name.toLowerCase());
  await page.goto("/app/");
  await page.getByRole("button", { name: "Hesabın yok mu? Kayıt ol" }).click();
  await page.getByLabel(role, { exact: true }).check();
  await page.getByLabel("Adın").fill(name);
  await page.getByLabel("E-posta").fill(email);
  await page.getByLabel("Parola").fill(PW);
  if (role === "Öğrenci") {
    await page.getByLabel("Sınıfın").selectOption("6");
    await page.getByLabel("Doğum yılın").fill(String(opts.birthYear ?? 2000));
  }
  if (role === "Öğretmen") await page.getByLabel("Davet kodu").fill(opts.invite ?? "e2e-davet");
  await page.getByRole("button", { name: "Kayıt ol" }).click();
  return email;
}

const MAIL_DIR = process.env.E2E_MAIL_DIR ?? "/tmp/tymm-e2e-mail";

/** E-posta dosyasındaki son bağlantıyı (doğrulama veya sıfırlama) döndürür. */
function mailLink(email: string, kind: "eposta-dogrula" | "sifre-sifirla"): string {
  const text = readFileSync(`${MAIL_DIR}/${email.toLowerCase().replace(/[^a-z0-9@.]/g, "_")}.txt`, "utf-8");
  const all = [...text.matchAll(new RegExp(`(http://[^\\s]*#/${kind}\\?t=[\\w.\\-]+)`, "g"))];
  const last = all[all.length - 1];
  if (!last?.[1]) throw new Error(`${email} için ${kind} bağlantısı yok`);
  return last[1];
}

async function newPage(browser: Browser) {
  const ctx = await browser.newContext({ locale: "tr-TR" });
  return ctx.newPage();
}

test("kayıt, soru çözme, ilerleme, oturum korunur, çıkış ve yeniden giriş", async ({ page }) => {
  const errors = watch(page);
  const email = await signup(page, "Öğrenci", "Ada");
  await expect(page.getByRole("heading", { name: "Bugün" })).toBeVisible();

  await page.getByRole("link", { name: "Soru" }).click();
  const options = page.getByRole("group", { name: "Şıklar" }).getByRole("button");
  await expect(options.first()).toBeVisible();
  const n = await options.count();
  expect(n).toBeGreaterThanOrEqual(3);
  await options.first().click();
  const feedback = page.locator(".feedback");
  await expect(feedback).toBeVisible();
  await expect(feedback).toContainText(/Doğru!|Bu sefer olmadı/);
  await expect(options.first()).toBeDisabled();             // cevap sonrası şıklar kilitli

  // klavye ile ikinci soru
  await page.getByRole("button", { name: "Sonraki soru" }).click();
  await expect(options.first()).toBeEnabled();
  await page.keyboard.press("2");
  await expect(feedback).toBeVisible();

  await page.getByRole("link", { name: "İlerleme" }).click();
  await expect(page.getByRole("heading", { name: "İlerlemem" })).toBeVisible();
  await expect(page.getByLabel("Konu haritası")).toContainText("Paydaları farklı kesirleri toplama");

  // yenileme sonrası oturum korunur
  await page.reload();
  await expect(page.getByRole("heading", { name: "İlerlemem" })).toBeVisible();

  await page.getByRole("button", { name: "Çıkış" }).click();
  await expect(page.getByRole("heading", { name: "Giriş yap" })).toBeVisible();
  await page.getByLabel("E-posta").fill(email);
  await page.getByLabel("Parola").fill("yanlis-parola-99");
  await page.getByRole("button", { name: "Giriş yap", exact: true }).last().click();
  await expect(page.getByRole("alert")).toContainText("E-posta veya parola hatalı");
  await page.getByLabel("Parola").fill(PW);
  await page.getByRole("button", { name: "Giriş yap", exact: true }).last().click();
  await expect(page.getByRole("heading", { name: "İlerlemem" })).toBeVisible();      // kaldığı ekrana döner
  expect(errors.filter((e) => !e.includes("/auth/login"))).toEqual([]);              // yanlış parola 401'i beklenen
});

test("SOS ipucu ve adım denetimi", async ({ page }) => {
  const errors = watch(page);
  await signup(page, "Öğrenci", "Deniz");
  await expect(page.getByRole("heading", { name: "Bugün" })).toBeVisible();
  await page.getByRole("link", { name: "SOS" }).click();
  await page.getByLabel("Soruyu yaz").fill("3x + 5 = 20");
  await page.getByRole("button", { name: "Yardım iste" }).click();
  await page.getByRole("button", { name: /İpucu al/ }).click();
  await expect(page.getByRole("button", { name: "İpucu al (1/3)" })).toBeVisible();
  await page.getByPlaceholder("Adımını yaz: 3x = 15").fill("3x = 15");
  await page.getByRole("button", { name: "Kontrol et" }).click();
  await expect(page.locator(".chat")).toContainText("3x = 15");
  await page.getByRole("button", { name: "Bitir" }).click();
  await expect(page.getByRole("heading", { name: "Oturum kapandı" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("tanılama baştan sona ve sonuç ekranı", async ({ page }) => {
  const errors = watch(page);
  await signup(page, "Öğrenci", "Ece");
  await expect(page.getByRole("heading", { name: "Bugün" })).toBeVisible();
  await page.goto("/app/#/tani");
  await page.getByRole("button", { name: "Başlat" }).click();
  const done = page.getByRole("heading", { name: "Tanılama sonucu" });
  for (let i = 1; i <= 40 && !(await done.isVisible()); i++) {
    await expect(page.getByText(`Soru ${i}`, { exact: true }).or(done)).toBeVisible();
    if (await done.isVisible()) break;
    await page.getByRole("group", { name: "Şıklar" }).getByRole("button").first().click();
    await expect(page.getByText(`Soru ${i + 1}`, { exact: true }).or(done)).toBeVisible();
  }
  await expect(page.getByRole("heading", { name: "Tanılama sonucu" })).toBeVisible();
  await expect(page.locator(".results li").first()).toBeVisible();
  expect(errors).toEqual([]);
});

test("ara verilen tanılama sayfa yenilense de sürer", async ({ page }) => {
  await signup(page, "Öğrenci", "Fırat");
  await expect(page.getByRole("heading", { name: "Bugün" })).toBeVisible();
  await page.goto("/app/#/tani");
  await page.getByRole("button", { name: "Başlat" }).click();
  await page.getByRole("group", { name: "Şıklar" }).getByRole("button").first().click();
  await expect(page.getByText("Soru 2")).toBeVisible();
  await page.getByRole("button", { name: "Ara ver" }).click();
  await page.reload();
  await expect(page.getByRole("heading", { name: /Ara verdin/ })).toBeVisible();
  await page.getByRole("button", { name: "Devam et" }).click();
  await expect(page.getByText("Soru 2")).toBeVisible();
});

test("Feynman: anlatım gönderilir, yazılan metin hata olursa kaybolmaz", async ({ page }) => {
  await signup(page, "Öğrenci", "Gül");
  await expect(page.getByRole("heading", { name: "Bugün" })).toBeVisible();
  await page.goto("/app/#/feynman");
  await page.getByRole("button", { name: "Başla" }).click();
  await expect(page.locator(".chat li")).toHaveCount(1);
  await page.route("**/turns", (r) => r.fulfill({ status: 503, body: "" }), { times: 1 });
  const box = page.getByLabel("Anlatımın");
  await box.fill("Paydaları eşitlerim, sonra payları toplarım.");
  await page.getByRole("button", { name: "Gönder", exact: true }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(box).toHaveValue("Paydaları eşitlerim, sonra payları toplarım.");
  await page.getByRole("button", { name: "Gönder", exact: true }).click();
  await expect(page.locator(".chat li")).toHaveCount(3);
});

test("18 yaş altı: veli kodla bağlar, öğrenci açılır, veli haftalık raporu görür", async ({ page, browser }) => {
  const errors = watch(page);
  await signup(page, "Öğrenci", "Mina", { birthYear: 2014 });
  await expect(page.getByRole("heading", { name: "Velinin onayı gerekiyor" })).toBeVisible();
  const code = await page.getByLabel("Veli bağlantı kodu").inputValue();
  expect(code.length).toBeGreaterThan(30);

  const vp = await newPage(browser);
  const gmail = await signup(vp, "Veli", "Zehra");
  await expect(vp.getByRole("heading", { name: "Çocuğumun haftası" })).toBeVisible();
  await expect(vp.getByText("E-postanı doğrula.")).toBeVisible();
  await vp.getByLabel("Çocuğunuzun ekranındaki kod").fill(code);
  await vp.getByRole("button", { name: "Bağla ve onay ver" }).click();
  await expect(vp.getByRole("alert")).toContainText("Önce e-postanı doğrula");       // doğrulanmadan bağlanamaz
  await vp.goto(mailLink(gmail, "eposta-dogrula"));
  await expect(vp.getByText("E-postan doğrulandı")).toBeVisible();
  await vp.getByRole("link", { name: "Uygulamaya dön" }).click();
  await expect(vp.getByRole("heading", { name: "Çocuğumun haftası" })).toBeVisible();
  await expect(vp.getByText("E-postanı doğrula.")).toHaveCount(0);
  await vp.getByLabel("Çocuğunuzun ekranındaki kod").fill("x".repeat(40));
  await vp.getByRole("button", { name: "Bağla ve onay ver" }).click();
  await expect(vp.getByRole("alert")).toContainText("kod geçersiz");
  await vp.getByLabel("Çocuğunuzun ekranındaki kod").fill(code);
  await vp.getByRole("button", { name: "Bağla ve onay ver" }).click();
  await expect(vp.getByLabel("Mina haftalık rapor")).toContainText("çalışma kaydı yok");

  await page.reload();                                       // yoklama beklemeden: oturum yenilenir
  await expect(page.getByRole("heading", { name: "Bugün" })).toBeVisible();
  await page.getByRole("link", { name: "Soru" }).click();
  await page.getByRole("group", { name: "Şıklar" }).getByRole("button").first().click();
  await expect(page.locator(".feedback")).toBeVisible();

  await vp.reload();
  await expect(vp.getByLabel("Mina haftalık rapor")).toContainText("Bu hafta 1 gün");
  await expect(vp.getByLabel("Mina haftalık rapor").getByRole("heading", { name: "Bu hafta ne yapabilirsiniz?" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("veli TYMM Plus satın alır: ödeme penceresi, PayTR bildirimi, abonelik aktif olur", async ({ page, browser }) => {
  await page.route("https://www.paytr.com/**", (r) => r.fulfill({ contentType: "text/html", body: "<p>PayTR test sayfası</p>" }));
  const sp = await newPage(browser);
  await signup(sp, "Öğrenci", "Deniz", { birthYear: 2014 });
  const code = await sp.getByLabel("Veli bağlantı kodu").inputValue();
  const gmail = await signup(page, "Veli", "Gül");
  await expect(page.getByRole("heading", { name: "Çocuğumun haftası" })).toBeVisible();     // kayıt bitti, e-posta yazıldı
  await page.goto(mailLink(gmail, "eposta-dogrula"));
  await page.getByRole("link", { name: "Uygulamaya dön" }).click();
  await page.getByLabel("Çocuğunuzun ekranındaki kod").fill(code);
  await page.getByRole("button", { name: "Bağla ve onay ver" }).click();
  await expect(page.getByRole("heading", { name: "TYMM Plus" })).toBeVisible();
  await expect(page.getByText("Test modu")).toBeVisible();

  await page.getByLabel("Telefon").fill("0555 111 22 33");
  await page.getByLabel("Fatura adresi").fill("Atatürk Cad. No:1 Kadıköy İstanbul");
  await page.getByRole("button", { name: "Ödemeye geç" }).click();
  await expect(page.locator("iframe[title='Güvenli ödeme']")).toHaveAttribute("src", "https://www.paytr.com/odeme/guvenli/e2etoken");

  // PayTR sunucudan sunucuya bildirim yollar: yanlış hash reddedilir, doğrusu aboneliği açar.
  const oid = readFileSync(process.env.E2E_PAY_FILE ?? "/tmp/tymm-e2e-last-oid", "utf-8");
  const mac = (salt: string) => createHmac("sha256", "e2e-key").update(`${oid}${salt}success14900`).digest("base64");
  const send = (hash: string) => page.request.post("/paytr/callback", { form: { merchant_oid: oid, status: "success", total_amount: "14900", hash } });
  expect((await send(mac("yanlis"))).status()).toBe(400);
  const ok = await send(mac("e2e-salt"));
  expect(await ok.text()).toBe("OK");
  await expect(page.getByText("TYMM Plus aktif")).toBeVisible({ timeout: 10_000 });
});

test("öğretmen: sınıf, kodla katılım, ısı haritası, ödev ve öğrenci tarafı", async ({ page, browser }) => {
  const tp = page;
  const errors = watch(tp);
  await tp.goto("/app/");
  await tp.getByRole("button", { name: "Hesabın yok mu? Kayıt ol" }).click();
  await tp.getByLabel("Öğretmen", { exact: true }).check();
  await tp.getByLabel("Adın").fill("Ayşe");
  await tp.getByLabel("E-posta").fill(uniq("ayse"));
  await tp.getByLabel("Parola").fill(PW);
  await tp.getByLabel("Davet kodu").fill("yanlis");
  await tp.getByRole("button", { name: "Kayıt ol" }).click();
  await expect(tp.getByRole("alert")).toContainText("davet kodu");
  await tp.getByLabel("Davet kodu").fill("e2e-davet");
  await tp.getByRole("button", { name: "Kayıt ol" }).click();

  await expect(tp.getByRole("heading", { name: "Sınıflarım" })).toBeVisible();
  await tp.getByLabel("Sınıf adı").fill("6-A");
  await tp.getByRole("button", { name: "Sınıf oluştur" }).click();
  await expect(tp.getByRole("heading", { name: "6-A" })).toBeVisible();
  await tp.getByRole("button", { name: "Sınıf kodunu göster" }).click();
  const code = await tp.getByLabel("Sınıf kodu").inputValue();

  const sp = await newPage(browser);
  await signup(sp, "Öğrenci", "Can");
  await sp.getByRole("link", { name: "İlerleme" }).click();
  await sp.getByLabel("Öğretmeninin verdiği kod").fill(code);
  await sp.getByRole("button", { name: "Katıl" }).click();
  await expect(sp.getByRole("status").filter({ hasText: "6-A sınıfına katıldın" })).toBeVisible();

  await tp.reload();
  await expect(tp.getByRole("table")).toContainText("Can");
  await tp.getByLabel("Kazanım").selectOption({ label: "Paydaları farklı kesirleri toplama" });
  await tp.getByRole("button", { name: "Ödevi gönder" }).click();
  await expect(tp.getByRole("status").filter({ hasText: "1 öğrenciye gönderildi" })).toBeVisible();
  await expect(tp.getByText("0/1 öğrenci tamamladı")).toBeVisible();

  await sp.getByRole("link", { name: "Bugün" }).click();
  await expect(sp.getByRole("heading", { name: "Öğretmeninden 1 ödev" })).toBeVisible();
  await sp.getByRole("link", { name: "Ödeve başla" }).click();
  await expect(sp.getByText("Öğretmen ödevi")).toBeVisible();

  // Canlı ders: 5 dk sonra başlayacak ders pencere içindedir; öğrenci katılır, yoklama öğretmene yansır.
  const soon = new Date(Date.now() + 5 * 60_000);
  const local = new Date(soon.getTime() - soon.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
  await tp.getByLabel("Konu").fill("Kesirlere giriş");
  await tp.getByLabel("Başlangıç").fill(local);
  await tp.getByRole("button", { name: "Dersi planla" }).click();
  await expect(tp.getByText("0/1 öğrenci katıldı")).toBeVisible();
  await sp.getByRole("link", { name: "Bugün" }).click();
  await sp.reload();
  await expect(sp.getByRole("heading", { name: "Canlı ders" })).toBeVisible();
  await sp.evaluate(() => { (window as unknown as { open: () => null }).open = () => null; });   // dış pencere açılmasın
  await sp.getByRole("button", { name: "Derse katıl" }).click();
  await expect(sp.getByRole("link", { name: /Pencere açılmadıysa/ })).toHaveAttribute("href", /^https:\/\/meet\.jit\.si\/tymm-/);
  await tp.reload();
  await expect(tp.getByText("1/1 öğrenci katıldı")).toBeVisible();
  expect(errors.filter((e) => !e.includes("/auth/register"))).toEqual([]);          // yanlış davet 403'ü beklenen
});

test("oturum yokken korumalı ekranlar giriş ister; geçersiz jeton giriş ekranına döner", async ({ page }) => {
  await page.goto("/app/");
  await expect(page.getByRole("heading", { name: "Giriş yap" })).toBeVisible();
  await page.evaluate(() => localStorage.setItem("tymm.session.v2", JSON.stringify(
    { token: "gecersiz.jeton", account: { id: "x", rol: "ogrenci", ad: "Hayalet", sinif: 6, aktif: true } })));
  await page.reload();
  await expect(page.getByRole("heading", { name: "Giriş yap" })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("tymm.session.v2"))).toBeNull();
});

test("parola sıfırlama: bağlantıyla yeni parola, eski parola ve eski oturum geçersiz", async ({ page, browser }) => {
  const email = await signup(page, "Öğrenci", "Sena");
  await expect(page.getByRole("heading", { name: "Bugün" })).toBeVisible();

  const other = await newPage(browser);                       // ikinci cihaz: açık oturum
  await other.goto("/app/");
  await other.getByLabel("E-posta").fill(email);
  await other.getByLabel("Parola").fill(PW);
  await other.getByRole("button", { name: "Giriş yap", exact: true }).last().click();
  await expect(other.getByRole("heading", { name: "Bugün" })).toBeVisible();

  const fresh = await newPage(browser);
  await fresh.goto("/app/");
  await fresh.getByRole("button", { name: "Parolamı unuttum" }).click();
  await fresh.getByLabel("E-posta").fill(email);
  await fresh.getByRole("button", { name: "Sıfırlama bağlantısı gönder" }).click();
  await expect(fresh.getByRole("status")).toContainText("kayıtlıysa");
  await fresh.goto(mailLink(email, "sifre-sifirla"));
  await fresh.getByLabel("Yeni parola").fill("Yepyeni-parola-55");
  await fresh.getByRole("button", { name: "Parolayı değiştir" }).click();
  await expect(fresh.getByText("Parolan değişti")).toBeVisible();

  await other.reload();                                        // eski oturum düştü: giriş ekranı
  await expect(other.getByRole("heading", { name: "Giriş yap" })).toBeVisible();
  await other.getByLabel("E-posta").fill(email);
  await other.getByLabel("Parola").fill(PW);
  await other.getByRole("button", { name: "Giriş yap", exact: true }).last().click();
  await expect(other.getByRole("alert")).toContainText("E-posta veya parola hatalı");
  await other.getByLabel("Parola").fill("Yepyeni-parola-55");
  await other.getByRole("button", { name: "Giriş yap", exact: true }).last().click();
  await expect(other.getByRole("heading", { name: "Bugün" })).toBeVisible();
});

test("yeni öğrenci gerçek içerik görür: Bugün görevleri, ders videosu, soru ve tanılama", async ({ page }) => {
  const errors = watch(page);
  await signup(page, "Öğrenci", "Elif");
  await expect(page.getByRole("heading", { name: "Bugün" })).toBeVisible();
  await expect(page.getByRole("note").filter({ hasText: "Taslak program" })).toBeVisible();
  await expect(page.locator(".task").first()).toBeVisible();           // plan boş değil

  await page.getByRole("link", { name: "Ders", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Ders videoları" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "6. sınıf (senin sınıfın)" })).toBeVisible();
  await page.getByRole("link", { name: "Kesirlerde çarpma dersini izle" }).click();
  await expect(page.getByTestId("anlatim")).toContainText("Kesirlerde çarpma");
  await page.getByRole("button", { name: "İleri" }).click();
  await page.getByRole("button", { name: "İleri" }).click();
  await expect(page.getByTestId("denklem")).toBeVisible();
  await page.getByRole("button", { name: "Oynat" }).click();
  await expect(page.getByRole("button", { name: "Duraklat" })).toBeVisible();
  await page.getByRole("button", { name: "Duraklat" }).click();
  while (await page.getByRole("button", { name: "İleri" }).isEnabled()) await page.getByRole("button", { name: "İleri" }).click();
  await expect(page.getByRole("link", { name: "Şimdi soru çöz" })).toBeVisible();

  await page.getByRole("link", { name: "Soru", exact: true }).click();
  const options = page.getByRole("group", { name: "Şıklar" }).getByRole("button");
  await expect(options).toHaveCount(4);
  await options.nth(1).click();
  await expect(page.locator(".feedback")).toBeVisible();

  await page.goto("/app/#/tani");
  await page.getByRole("button", { name: /Başla|başla/ }).first().click();
  await expect(page.getByRole("group", { name: "Şıklar" }).getByRole("button")).toHaveCount(4);
  expect(errors).toEqual([]);
});

test("çözümlü soru: ipucu merdiveni, adım adım iki yol, şık açıklaması, video çözüm; ders özeti ve kontrol", async ({ page }) => {
  const errors = watch(page);
  await signup(page, "Öğrenci", "Deniz");
  await expect(page.getByRole("heading", { name: "Bugün" })).toBeVisible();
  await page.getByRole("link", { name: "Soru", exact: true }).click();
  await expect(page.getByLabel("Soru bilgisi")).toContainText(/Temel|Orta|Yeni nesil/);
  await page.getByRole("button", { name: /İpucu al/ }).click();
  await expect(page.getByLabel("İpuçları").locator("li")).toHaveCount(1);
  await expect(page.getByLabel("İpuçları")).toContainText(/Nereden başlamalı|Ne isteniyor/);
  await page.getByRole("group", { name: "Şıklar" }).getByRole("button").first().click();
  const sol = page.getByRole("region", { name: "Çözüm" });
  await expect(sol).toContainText("Doğru cevap:");
  await expect(sol.getByRole("tab")).toHaveCount(2);
  await sol.getByRole("tab").nth(1).click();
  await expect(sol.getByRole("tabpanel").locator("li").first()).toBeVisible();
  await sol.getByText("Neden diğer şıklar yanlış?").click();
  await expect(sol.locator(".why li")).toHaveCount(4);
  await sol.getByRole("button", { name: /Video çözümü izle/ }).click();
  await expect(sol.getByTestId("anlatim")).toBeVisible();
  await expect(page.getByRole("button", { name: /İpucu al|Bir ipucu daha/ })).toHaveCount(0);   // cevap sonrası ipucu kapalı

  await page.goto("/app/#/ders?dugum=frac_mul");
  await expect(page.getByLabel("Konu özeti")).toContainText("Sık yapılan hatalar");
  await expect(page.getByText("Anladın mı? Kontrol sorusu 1 / 3")).toBeVisible();
  await page.getByRole("group", { name: "Şıklar" }).getByRole("button").nth(2).click();
  await expect(page.getByRole("region", { name: "Çözüm" })).toContainText("Doğru cevap:");
  await page.getByRole("button", { name: "Sonraki kontrol sorusu" }).click();
  await expect(page.getByText("Anladın mı? Kontrol sorusu 2 / 3")).toBeVisible();
  expect(errors).toEqual([]);
});

test("LGS denemesi: süre, optik form, işaretleme, yenilemede kalıcılık, teslim, karne ve yanlışları tekrar", async ({ page }) => {
  const errors = watch(page);
  await signup(page, "Öğrenci", "Deniz");
  await expect(page.getByRole("heading", { name: "Bugün" })).toBeVisible();
  await page.getByRole("link", { name: "Deneme", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Deneme ve test" })).toBeVisible();
  await page.getByRole("button", { name: "Denemeyi başlat" }).click();

  await expect(page.getByRole("timer")).toContainText(/(39|40):\d\d/);
  const optik = page.getByRole("navigation", { name: "Soru listesi" }).getByRole("button");
  await expect(optik).toHaveCount(20);
  await page.getByRole("group", { name: "Şıklar" }).getByRole("button").nth(1).click();
  await expect(optik.nth(0)).toHaveAccessibleName("Soru 1, cevap B");
  await page.getByRole("button", { name: "Sonraki →" }).click();
  await page.getByRole("button", { name: /Sonra bakacağım/ }).click();
  await expect(optik.nth(1)).toHaveAccessibleName("Soru 2, boş, işaretli");
  await optik.nth(2).click();
  await page.getByRole("group", { name: "Şıklar" }).getByRole("button").nth(0).click();
  await expect(page.getByText("2/20 cevaplandı · 1 işaretli")).toBeVisible();

  await page.reload();                                               // kaldığı yerden sürer
  await expect(optik.nth(0)).toHaveAccessibleName("Soru 1, cevap B");
  await expect(optik.nth(1)).toHaveAccessibleName("Soru 2, boş, işaretli");
  await page.getByRole("button", { name: "Sınavı bitir" }).first().click();
  await expect(page.getByText("18 boş, 1 işaretli soru var.", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Evet, bitir" }).click();

  await expect(page.getByRole("heading", { name: "LGS Matematik Denemesi: sonuç" })).toBeVisible();
  await expect(page.getByLabel("Özet")).toContainText("Net");
  await expect(page.getByText("Boş").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Konu bazında" })).toBeVisible();
  await page.getByRole("tab", { name: /Boşlar \(18\)/ }).click();
  await expect(page.getByRole("article")).toHaveCount(18);
  await expect(page.getByRole("article").first().getByText(/Doğru cevap:/)).toBeVisible();
  await page.getByRole("button", { name: /Yanlış ve boşlarımı tekrar çöz/ }).click();
  await expect(page.getByText(/^Yanlışlarını tekrar çöz/)).toBeVisible();
  await expect(optik.count()).resolves.toBeGreaterThanOrEqual(18);

  await page.getByRole("link", { name: "Deneme", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Yarım kalan/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /LGS Matematik Denemesi/ })).toBeVisible();    // geçmiş listesi
  expect(errors).toEqual([]);
});

test("konu testi: konu seçimi, tümünü cevapla, zayıf nokta planı ve ders bağlantısı", async ({ page }) => {
  const errors = watch(page);
  await signup(page, "Öğrenci", "Ece");
  await expect(page.getByRole("heading", { name: "Bugün" })).toBeVisible();
  await page.goto("/app/#/deneme");
  await page.getByLabel("Soru sayısı").selectOption("5");
  await page.getByLabel("Kesirlerde çarpma").check();
  await page.getByRole("button", { name: "Testi başlat (1 konu)" }).click();
  await expect(page.getByRole("timer")).toContainText(/07:\d\d/);       // 5 × 90 sn
  for (let i = 0; i < 5; i++) {
    await page.getByRole("navigation", { name: "Soru listesi" }).getByRole("button").nth(i).click();
    await page.getByRole("group", { name: "Şıklar" }).getByRole("button").nth(3).click();
  }
  await expect(page.getByText("5/5 cevaplandı")).toBeVisible();
  await page.getByRole("button", { name: "Sınavı bitir" }).first().click();
  await page.getByRole("button", { name: "Evet, bitir" }).click();
  await expect(page.getByRole("heading", { name: /Konu testi: Kesirlerde çarpma: sonuç/ })).toBeVisible();
  const net = Number((await page.getByLabel("Özet").locator(".accent strong").textContent()) ?? "x");
  expect(Number.isFinite(net)).toBe(true);
  if (await page.getByRole("heading", { name: "Zayıf noktaların ve çalışma planın" }).isVisible()) {
    await expect(page.getByRole("link", { name: "Dersi izle" }).first()).toBeVisible();
  }
  expect(errors).toEqual([]);
});
