import { expect, test } from "@playwright/test";
import {
  MuxMock,
  assistantEntry,
  mockSubmit,
  trackErrors,
  userEntry,
  pickSession,
} from "./harness";

test("ask card offers options and sends the chosen one", async ({
  page,
  request,
}) => {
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
  mockSubmit(page, async (body, call) => {
    if (call === 1) {
      mux.emitTranscript(
        [userEntry(body.clientMessageId ?? "u1", body.text ?? "", 1)],
        {
          ask: { question: "你想聊谁？", options: ["张三", "李四"] },
          list: { id: picked.session.id, message_count: 1 },
        },
      );
      return;
    }
    const first = mux.state.transcript[0];
    mux.emitTranscript(
      [
        first,
        userEntry(body.clientMessageId ?? "u2", body.text ?? "", 2),
        assistantEntry("张三走进房间，看见桌上有一封信。", 3),
      ],
      {
        ask: null,
        list: { id: picked.session.id, message_count: 3 },
      },
    );
  });

  await page.goto(picked.url);
  const composer = page.getByRole("textbox", { name: "输入问题" });
  await composer.fill("我想聊一个人物");
  await composer.press("Enter");

  await expect(page.getByText("你想聊谁？")).toBeVisible();
  await page.getByRole("button", { name: "张三", exact: true }).click();
  await expect(
    page.getByText("张三走进房间，看见桌上有一封信。"),
  ).toBeVisible();

  expect(errors).toEqual([]);
});

test("cancelled turn renders stopped state and keeps partial text", async ({
  page,
  request,
}) => {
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
  mockSubmit(page, async (body, call) => {
    if (call === 1) {
      mux.emitTranscript(
        [
          userEntry(body.clientMessageId ?? "u1", body.text ?? "", 1, 1),
          assistantEntry("先说到这里", 2, "cancelled", 1),
        ],
        {
          latest: mux.turn("cancelled", "先说到这里"),
          list: { id: picked.session.id, message_count: 2 },
        },
      );
      return;
    }
    if (call === 3) {
      mux.emitTranscript(
        [
          ...mux.state.transcript,
          userEntry(body.clientMessageId ?? "u3", body.text ?? "", 6, 3),
        ],
        {
          latest: mux.turn("cancelled", "", 3),
          list: { id: picked.session.id, message_count: 6 },
        },
      );
      return;
    }
    mux.emitTranscript(
      [
        ...mux.state.transcript,
        userEntry(body.clientMessageId ?? "u2", body.text ?? "", 3, 2),
        {
          seq: 4,
          turn: 2,
          type: "assistant/message",
          message: {
            role: "assistant",
            content: [{ type: "tool-call", text: "" }],
          },
          turnStatus: "interrupted",
        },
        {
          seq: 5,
          turn: 2,
          type: "assistant/message",
          message: {
            role: "assistant",
            content: [{ type: "reasoning", text: "" }],
          },
          turnStatus: "interrupted",
        },
      ],
      {
        latest: mux.turn("cancelled", ""),
        list: { id: picked.session.id, message_count: 5 },
      },
    );
  });

  await page.goto(picked.url);
  const composer = page.getByRole("textbox", { name: "输入问题" });
  await composer.fill("继续讲");
  await composer.press("Enter");

  await expect(page.getByText("先说到这里")).toBeVisible();
  await expect(page.getByText("这次已停止。")).toBeVisible();

  // Turn 2 stops during the tool phase: two empty cancelled step entries must
  // still produce exactly one stopped note for the turn, with no placeholder.
  await composer.fill("换个说法");
  await composer.press("Enter");
  await expect(page.getByText("这次已停止。")).toHaveCount(2);
  await expect(page.getByText("（没有返回内容）")).toHaveCount(0);

  // Turn 3 stops before its first assistant entry: only a terminal
  // latestTurn exists, and it must still surface one stopped note.
  await composer.fill("先别回答");
  await composer.press("Enter");
  await expect(page.getByText("这次已停止。")).toHaveCount(3);

  expect(errors).toEqual([]);
});

test("tool phase shows a working placeholder until text arrives", async ({
  page,
  request,
}) => {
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
  mockSubmit(page, async (body) => {
    mux.emitTranscript(
      [userEntry(body.clientMessageId ?? "u1", body.text ?? "", 1)],
      {
        active: mux.turn("running", ""),
        list: { id: picked.session.id, message_count: 1 },
      },
    );
    await new Promise((resolve) => setTimeout(resolve, 600));
    mux.emitTranscript(
      [
        userEntry(body.clientMessageId ?? "u1", body.text ?? "", 1),
        assistantEntry("回答", 2, "completed", 1),
      ],
      {
        active: null,
        latest: mux.turn("completed", "回答"),
        list: { id: picked.session.id, message_count: 2 },
      },
    );
  });

  await page.goto(picked.url);
  const composer = page.getByRole("textbox", { name: "输入问题" });
  await composer.fill("谁在场？");
  await composer.press("Enter");

  const working = page.getByTestId("assistant-working");
  await expect(working).toBeVisible();
  await expect(working).toContainText("在翻书…");
  await expect(page.getByText("回答")).toBeVisible();
  await expect(working).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("reconnect after dropped stream reloads without duplicate bubbles", async ({
  page,
  request,
}) => {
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
  mockSubmit(page, async (body) => {
    const user = userEntry(body.clientMessageId ?? "u1", body.text ?? "", 1);
    mux.emitTranscript([user], {
      list: { id: picked.session.id, message_count: 1 },
    });
    mux.state.transcript = [
      user,
      assistantEntry("前半段，后半段。", 2),
    ];
    mux.state.list = { ...mux.state.list, message_count: 2 };
    mux.closeAll();
  });

  await page.goto(picked.url);
  const composer = page.getByRole("textbox", { name: "输入问题" });
  await composer.fill("讲一段");
  await composer.press("Enter");

  await expect(page.getByText("前半段，后半段。")).toBeVisible({
    timeout: 15_000,
  });
  await expect(page.getByText("前半段，后半段。")).toHaveCount(1);
  await expect(page.getByText("讲一段")).toHaveCount(1);

  expect(errors).toEqual([]);
});

test("active turn snapshot reattaches after reload", async ({
  page,
  request,
}) => {
  const errors = trackErrors(page);
  const picked = await pickSession(request);
  const mux = new MuxMock({
    sessionId: picked.session.id,
    transcript: [userEntry("durable-u1", "问一个长问题", 1)],
    active: null,
    latest: null,
    ask: null,
    list: { id: picked.session.id, message_count: 1 },
  });
  mux.state.active = mux.turn("running", "半截回答");
  mux.state.latest = mux.turn("running", "半截回答");
  mux.state.list = {
    ...mux.state.list,
    active_turn: 1,
    status: "running",
  };
  await mux.install(page);

  await page.goto(picked.url);
  await expect(page.getByText("在翻书…")).toBeVisible();
  await expect(page.getByText("半截回答")).toBeVisible();

  await page.reload();
  await expect(page.getByText("在翻书…")).toBeVisible();
  await expect(page.getByText("半截回答")).toBeVisible();

  expect(errors).toEqual([]);
});

test("error turn shows failure note", async ({ page, request }) => {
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
  await page.route("**/api/harness/sessions/*/messages", async (route) => {
    await route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({ detail: "模型暂时不可用" }),
    });
  });

  await page.goto(picked.url);
  const composer = page.getByRole("textbox", { name: "输入问题" });
  await composer.fill("再答一次");
  await composer.press("Enter");

  await expect(
    page.getByText("这次没有顺利完成，可以再问一次。"),
  ).toBeVisible();
  await expect(composer).toBeVisible();

  const unexpected = errors.filter(
    (item) => !item.includes("status of 500"),
  );
  expect(unexpected).toEqual([]);
});
