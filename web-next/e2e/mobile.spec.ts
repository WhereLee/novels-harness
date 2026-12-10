import { expect, test, type APIRequestContext } from "@playwright/test";

type Book = { id: string; title: string };
type Session = { id: string; answered_count?: number; message_count?: number };

async function pickSession(request: APIRequestContext): Promise<string> {
  const books = (await (
    await request.get("/api/books")
  ).json()) as Book[];
  test.skip(books.length === 0, "本地书库为空");
  for (const book of books) {
    const sessions = (await (
      await request.get(`/api/books/${book.id}/sessions`)
    ).json()) as Session[];
    const session =
      sessions.find((item) => (item.answered_count ?? 0) > 0) ?? sessions[0];
    if (session) {
      return `/books/${book.id}/sessions/${session.id}`;
    }
  }
  test.skip(true, "这本书还没有会话");
  throw new Error("unreachable");
}

test("mobile drawer exposes the narration switch and has no horizontal overflow", async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });

  const url = await pickSession(request);
  await page.goto(url);

  await expect(page.getByRole("textbox", { name: "输入问题" })).toBeVisible();
  const openDrawer = page.getByRole("button", { name: "打开会话" });
  await openDrawer.click();

  const toggle = page.getByRole("checkbox", { name: "边查边说（旁白）" });
  await expect(toggle).toBeVisible();
  await toggle.uncheck();

  await page.keyboard.press("Escape");
  await expect(toggle).toBeHidden();

  await openDrawer.click();
  await expect(
    page.getByRole("checkbox", { name: "边查边说（旁白）" }),
  ).not.toBeChecked();
  await page.keyboard.press("Escape");

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(1);

  expect(errors).toEqual([]);
});
