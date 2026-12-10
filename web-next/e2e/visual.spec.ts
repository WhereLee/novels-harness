import { expect, test } from "@playwright/test";

test("library layout snapshots at three widths", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });

  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.locator(".book-row").first()).toBeVisible();

  const mask = [
    page.locator(".book-row"),
    page.locator(".shelf-count"),
  ];
  for (const width of [390, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await expect(page.locator(".book-row").first()).toBeVisible();
    await expect(page).toHaveScreenshot(`library-${width}.png`, {
      fullPage: true,
      mask,
      maskColor: "#f7f1e6",
      animations: "disabled",
    });
  }

  expect(errors).toEqual([]);
});
