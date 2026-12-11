import { expect, test } from "@playwright/test";
import { pickSession, trackErrors } from "./harness";

test("mobile drawer opens and closes without horizontal overflow", async ({
  page,
  request,
}) => {
  const errors = trackErrors(page);

  const picked = await pickSession(request);
  await page.goto(picked.url);

  await expect(page.getByRole("textbox", { name: "输入问题" })).toBeVisible();
  const openDrawer = page.getByRole("button", { name: "会话列表" });
  await openDrawer.click();

  await expect(page.getByRole("button", { name: "新对话" }).first()).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(1);

  expect(errors).toEqual([]);
});
