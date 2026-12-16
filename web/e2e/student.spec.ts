import { expect, test, type Page } from "@playwright/test";

// Her test kendi öğrencisini kaydeder: testler bağımsız ve paralel çalışabilir.
async function register(page: Page, name: string, birthYear = 2014) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.goto("/app/");
  await page.getByLabel("Adın").fill(name);
  await page.getByLabel("Sınıfın").selectOption("6");
  await page.getByLabel("Doğum yılın").fill(String(birthYear));
  await page.getByRole("button", { name: "Başla" }).click();
  return errors;
}

async function approve(page: Page) {
  await expect(page.getByRole("heading", { name: "Velinin onayı gerekiyor" })).toBeVisible();
  const go = page.getByRole("button", { name: "Onayla ve başla" });
  await expect(go).toBeDisabled();                         // kutucuk işaretlenmeden onay yok
  await page.getByLabel("Ben bu öğrencinin velisiyim ve onay veriyorum.").check();
  await go.click();
  await expect(page.getByRole("heading", { name: "Bugün" })).toBeVisible();
}

test("kayıt, veli onayı, soru çözme ve ilerleme", async ({ page }) => {
  const errors = await register(page, "Ada");
  await approve(page);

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
  expect(errors).toEqual([]);
});

test("yetişkin öğrenci onaysız başlar; SOS ipucu ve adım denetimi", async ({ page }) => {
  const errors = await register(page, "Deniz", 2000);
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
  const errors = await register(page, "Ece");
  await approve(page);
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
  await register(page, "Fırat");
  await approve(page);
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
  await register(page, "Gül");
  await approve(page);
  await page.goto("/app/#/feynman");
  await page.getByRole("button", { name: "Başla" }).click();
  await expect(page.locator(".chat li")).toHaveCount(1);
  await page.route("**/turns", (r) => r.fulfill({ status: 503, body: "" }), { times: 1 });
  const box = page.getByLabel("Anlatımın");
  await box.fill("Paydaları eşitlerim, sonra payları toplarım.");
  await page.getByRole("button", { name: "Gönder" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(box).toHaveValue("Paydaları eşitlerim, sonra payları toplarım.");
  await page.getByRole("button", { name: "Gönder" }).click();
  await expect(page.locator(".chat li")).toHaveCount(3);
});
