import { expect, test } from "@playwright/test";
import { MuxMock, pickSession, trackErrors } from "./harness";

test("model picker switches the active model", async ({ page, request }) => {
  const errors = trackErrors(page);
  const picked = await pickSession(request);
  const mux = new MuxMock({
    sessionId: picked.session.id,
    transcript: [],
    active: null,
    latest: null,
    ask: null,
    list: { id: picked.session.id },
  });
  await mux.install(page);

  let state = {
    current: "mimo-flash",
    models: [
      {
        alias: "mimo-flash",
        name: "MiMo Flash",
        provider: "mimo",
        model: "mimo-v2.6-flash",
        available: true,
      },
      {
        alias: "deepseek-flash",
        name: "DeepSeek Flash",
        provider: "deepseek",
        model: "deepseek-flash",
        available: true,
      },
    ],
  };
  const posted: unknown[] = [];
  await page.route("**/api/models/select", async (route) => {
    posted.push(route.request().postDataJSON());
    state = { ...state, current: "deepseek-flash" };
    await route.fulfill({ json: state });
  });
  await page.route("**/api/models", async (route) => {
    await route.fulfill({ json: state });
  });

  await page.goto(picked.url);
  const select = page.getByRole("combobox", { name: "切换模型" });
  await expect(select).toHaveValue("mimo-flash");
  await select.selectOption("deepseek-flash");
  await expect(select).toHaveValue("deepseek-flash");
  expect(posted).toEqual([{ alias: "deepseek-flash" }]);
  expect(errors).toEqual([]);
});
