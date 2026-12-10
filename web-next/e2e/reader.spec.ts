import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

type Book = { id: string; title: string };
type Session = { id: string; answered_count?: number; message_count?: number };

type Picked = { book: Book; session: Session; url: string };

async function pickSession(request: APIRequestContext): Promise<Picked> {
  const booksResponse = await request.get("/api/books");
  expect(booksResponse.ok()).toBeTruthy();
  const books = (await booksResponse.json()) as Book[];
  test.skip(books.length === 0, "本地书库为空，先上传一本书再跑 E2E");

  for (const book of books) {
    const sessionsResponse = await request.get(
      `/api/books/${book.id}/sessions`,
    );
    if (!sessionsResponse.ok()) continue;
    const sessions = (await sessionsResponse.json()) as Session[];
    const session =
      sessions.find((item) => (item.answered_count ?? 0) > 0) ?? sessions[0];
    if (!session) continue;
    return {
      book,
      session,
      url: `/books/${book.id}/sessions/${session.id}`,
    };
  }
  test.skip(true, "这本书还没有会话，先问一个问题再跑 E2E");
  throw new Error("unreachable");
}

async function pickSessionWithCitations(
  request: APIRequestContext,
): Promise<Picked> {
  const books = (await (await request.get("/api/books")).json()) as Book[];
  for (const book of books) {
    const sessions = (await (
      await request.get(`/api/books/${book.id}/sessions`)
    ).json()) as Session[];
    for (const session of sessions.slice(0, 25)) {
      const response = await request.get(`/api/sessions/${session.id}`);
      if (!response.ok()) continue;
      const detail = (await response.json()) as {
        turns?: Array<{ citations?: unknown[] }>;
      };
      if (
        (detail.turns ?? []).some(
          (turn) => (turn.citations ?? []).length > 0,
        )
      ) {
        return {
          book,
          session,
          url: `/books/${book.id}/sessions/${session.id}`,
        };
      }
    }
  }
  test.skip(true, "没有带引用的会话，先问一个引用问题再跑 E2E");
  throw new Error("unreachable");
}

async function pickLongSession(request: APIRequestContext): Promise<Picked> {
  const books = (await (await request.get("/api/books")).json()) as Book[];
  for (const book of books) {
    const sessions = (await (
      await request.get(`/api/books/${book.id}/sessions`)
    ).json()) as Session[];
    for (const session of sessions.slice(0, 30)) {
      const response = await request.get(`/api/sessions/${session.id}`);
      if (!response.ok()) continue;
      const detail = (await response.json()) as {
        turns?: Array<{ answer?: string }>;
      };
      if (
        (detail.turns ?? []).some(
          (turn) => (turn.answer ?? "").length >= 800,
        )
      ) {
        return {
          book,
          session,
          url: `/books/${book.id}/sessions/${session.id}`,
        };
      }
    }
  }
  test.skip(true, "没有长回答会话，先问一个长问题再跑 E2E");
  throw new Error("unreachable");
}

function trackErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(`pageerror: ${error.message}`));
  page.on("console", (message) => {
    if (message.type() === "error") {
      errors.push(`console: ${message.text()}`);
    }
  });
  return errors;
}

test("library lists books and opens the reader", async ({ page, request }) => {
  const errors = trackErrors(page);
  const picked = await pickSession(request);

  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText(
    "继续读，继续聊",
  );

  await page.goto(picked.url);
  await expect(page.getByRole("textbox", { name: "输入问题" })).toBeVisible();
  await expect(page.getByRole("button", { name: "回书房" })).toBeVisible();
  await expect(
    page.getByRole("checkbox", { name: "边查边说（旁白）" }),
  ).toBeVisible();
  await page.locator(".session-row-wrap").first().hover();
  await expect(
    page.getByRole("button", { name: /删除会话/ }).first(),
  ).toBeVisible();

  expect(errors).toEqual([]);
});

test("upload dialog prefills the title and can cancel", async ({ page }) => {
  const errors = trackErrors(page);
  await page.goto("/");
  await page.locator('input[type="file"]').setInputFiles({
    name: "我的小说.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("第一章 开端\n张三走进房间。\n", "utf-8"),
  });

  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("放进来的是哪本书？");
  await expect(dialog.getByLabel("书名")).toHaveValue("我的小说");

  await dialog.getByRole("button", { name: "取消" }).click();
  await expect(dialog).toBeHidden();

  expect(errors).toEqual([]);
});

test("session delete API removes a disposable session", async ({
  request,
}) => {
  const books = (await (await request.get("/api/books")).json()) as Book[];
  test.skip(books.length === 0, "本地书库为空");
  const created = (await (
    await request.post(`/api/books/${books[0].id}/sessions`)
  ).json()) as { id: string };
  const deleted = await request.delete(`/api/sessions/${created.id}`);
  expect(deleted.ok()).toBeTruthy();
  const missing = await request.get(`/api/sessions/${created.id}`);
  expect(missing.status()).toBe(404);
});

test("deleting the active session asks in-app and leaves a usable page", async ({
  page,
  request,
}) => {
  const errors = trackErrors(page);
  const failed: string[] = [];
  page.on("response", (response) => {
    if (response.status() === 404) failed.push(response.url());
  });
  const picked = await pickSession(request);
  const created = (await (
    await request.post(`/api/books/${picked.book.id}/sessions`)
  ).json()) as { id: string };
  await page.goto(`/books/${picked.book.id}/sessions/${created.id}`);
  await expect(page.getByRole("textbox", { name: "输入问题" })).toBeVisible();

  const activeRow = page.locator(".session-row-wrap", {
    has: page.locator(".session-row.is-active"),
  });
  const confirm = page.getByRole("dialog");
  await activeRow.getByRole("button", { name: /删除会话/ }).click();
  await expect(confirm).toBeVisible();
  await expect(confirm).toContainText("删除这段对话？");
  await expect(confirm).toContainText("删除后不可恢复");
  await confirm.getByRole("button", { name: "取消", exact: true }).click();
  await expect(confirm).toBeHidden();
  await expect(page).toHaveURL(new RegExp(created.id));

  await activeRow.getByRole("button", { name: /删除会话/ }).click();
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "删除", exact: true }).click();

  await expect(page).not.toHaveURL(new RegExp(created.id));
  await expect(page.getByRole("textbox", { name: "输入问题" })).toBeVisible();
  expect(failed).toEqual([]);
  expect(errors).toEqual([]);
});

test("narration switch is saved across reloads", async ({ page, request }) => {
  const errors = trackErrors(page);
  const picked = await pickSession(request);
  await page.goto(picked.url);

  const toggle = page.getByRole("checkbox", { name: "边查边说（旁白）" });
  await expect(toggle).toBeChecked();
  await toggle.uncheck();
  await expect(toggle).not.toBeChecked();
  await page.reload();
  await expect(
    page.getByRole("checkbox", { name: "边查边说（旁白）" }),
  ).not.toBeChecked();

  await page
    .getByRole("checkbox", { name: "边查边说（旁白）" })
    .check();
  await page.reload();
  await expect(
    page.getByRole("checkbox", { name: "边查边说（旁白）" }),
  ).toBeChecked();

  expect(errors).toEqual([]);
});

test("citation drawer opens the original text and closes with Escape", async ({
  page,
  request,
}) => {
  const errors = trackErrors(page);
  const picked = await pickSessionWithCitations(request);
  await page.goto(picked.url);
  await expect(page.getByRole("textbox", { name: "输入问题" })).toBeVisible();

  const citation = page.getByRole("button", { name: /引用 \d+ 处/ }).first();
  if ((await citation.count()) === 0) {
    test.skip(true, "这个会话没有引用，换一个带引用的会话再跑");
  }
  await expect(citation).toBeVisible();
  await citation.click();
  const drawer = page.locator(".dialog-content.citation");
  await expect(drawer).toBeVisible();
  await expect(drawer).toContainText("原文");
  await expect(drawer).toContainText("引用只用于回到原文");

  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();

  expect(errors).toEqual([]);
});

test("citation drawer traps focus and restores it", async ({
  page,
  request,
}) => {
  const errors = trackErrors(page);
  const picked = await pickSessionWithCitations(request);
  await page.goto(picked.url);
  await expect(page.getByRole("textbox", { name: "输入问题" })).toBeVisible();

  const citation = page.getByRole("button", { name: /引用 \d+ 处/ }).first();
  if ((await citation.count()) === 0) {
    test.skip(true, "这个会话没有引用");
  }
  await citation.click();
  const drawer = page.locator(".dialog-content.citation");
  await expect(drawer).toBeVisible();

  await page.keyboard.press("Tab");
  const inside = await page.evaluate(() => {
    const dialog = document.querySelector(".dialog-content.citation");
    return Boolean(dialog?.contains(document.activeElement));
  });
  expect(inside).toBe(true);

  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(citation).toBeFocused();

  expect(errors).toEqual([]);
});

test("responsive widths keep the reader usable", async ({ page, request }) => {
  const errors = trackErrors(page);
  const picked = await pickSession(request);

  for (const width of [390, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(picked.url);
    await expect(
      page.getByRole("textbox", { name: "输入问题" }),
    ).toBeVisible();
    const column = page.locator(".chat-inner").first();
    const box = await column.boundingBox();
    expect(box).not.toBeNull();
    expect(box!.width).toBeLessThanOrEqual(780);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflow).toBeLessThanOrEqual(1);
    if (width === 390) {
      await expect(
        page.getByRole("button", { name: "打开会话" }),
      ).toBeVisible();
    }
  }

  expect(errors).toEqual([]);
});

test("long answer scrolls without breaking the reading column", async ({
  page,
  request,
}) => {
  const errors = trackErrors(page);
  const picked = await pickLongSession(request);
  await page.goto(picked.url);
  await expect(page.getByRole("textbox", { name: "输入问题" })).toBeVisible();

  const metrics = await page.evaluate(() => {
    const scroll = document.querySelector(".chat-scroll") as HTMLElement;
    return {
      scrollHeight: scroll?.scrollHeight ?? 0,
      clientHeight: scroll?.clientHeight ?? 0,
      overflow:
        document.documentElement.scrollWidth - window.innerWidth,
    };
  });
  expect(metrics.scrollHeight).toBeGreaterThan(metrics.clientHeight);
  expect(metrics.overflow).toBeLessThanOrEqual(1);

  await page.evaluate(() => {
    const scroll = document.querySelector(".chat-scroll") as HTMLElement;
    scroll.scrollTop = scroll.scrollHeight;
  });
  await expect(
    page.getByRole("textbox", { name: "输入问题" }),
  ).toBeVisible();

  expect(errors).toEqual([]);
});

test("reduced motion collapses animations", async ({ page, request }) => {
  const errors = trackErrors(page);
  const picked = await pickSession(request);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(picked.url);
  await expect(page.getByRole("textbox", { name: "输入问题" })).toBeVisible();

  const values = await page.evaluate(() => {
    const button = document.querySelector(".primary-button") as HTMLElement;
    const style = getComputedStyle(button);
    return {
      animationDuration: style.animationDuration,
      animationIterationCount: style.animationIterationCount,
      transitionDuration: style.transitionDuration,
    };
  });
  expect(values.animationDuration).toBe("0.001s");
  expect(values.animationIterationCount).toBe("1");
  expect(values.transitionDuration).toBe("0.001s");

  expect(errors).toEqual([]);
});

test("1440 layout keeps a readable measure and an accessible composer", async ({
  page,
  request,
}) => {
  const errors = trackErrors(page);
  const picked = await pickSession(request);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(picked.url);

  const column = page.locator(".chat-inner").first();
  await expect(column).toBeVisible();
  const box = await column.boundingBox();
  expect(box).not.toBeNull();
  expect(box!.width).toBeLessThanOrEqual(780);
  expect(box!.width).toBeGreaterThanOrEqual(560);

  const composer = page.getByRole("textbox", { name: "输入问题" });
  await composer.focus();
  await expect(composer).toBeFocused();

  expect(errors).toEqual([]);
});
