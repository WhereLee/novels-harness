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

test("progress narration shows the current step and folds after completion", async ({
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
  const callEntry = {
    seq: 2,
    turn: 1,
    type: "assistant/message",
    message: {
      role: "assistant",
      content: [
        {
          type: "tool-call",
          id: "c1",
          name: "search_text",
          arguments: '{"query":"陆三弦"}',
        },
      ],
    },
  };
  const resultEntry = {
    seq: 3,
    type: "tool/result",
    message: {
      role: "tool",
      toolCallId: "c1",
      content: [{ type: "text", text: "命中一行" }],
    },
  };
  mockSubmit(page, async (body) => {
    const user = userEntry(body.clientMessageId ?? "u1", body.text ?? "", 1);
    mux.emitTranscript([user, callEntry], {
      active: mux.turn("running", "", 1),
      list: { id: picked.session.id, message_count: 1 },
    });
    await new Promise((resolve) => setTimeout(resolve, 600));
    mux.emitTranscript(
      [user, callEntry, resultEntry, assistantEntry("回答", 4, "completed", 1)],
      {
        active: null,
        latest: mux.turn("completed", "回答", 1),
        list: { id: picked.session.id, message_count: 2 },
      },
    );
  });

  await page.goto(picked.url);
  const composer = page.getByRole("textbox", { name: "输入问题" });
  await composer.fill("陆三弦是谁？");
  await composer.press("Enter");

  const current = page.getByTestId("progress-current");
  await expect(current).toContainText("检索原文");
  await expect(current).toContainText("陆三弦");

  await expect(page.getByText("回答")).toBeVisible();
  const summary = page.getByTestId("progress-summary").first();
  await expect(summary).toContainText("过程 1 步");
  await summary.getByRole("button").click();
  await expect(summary).toContainText("检索原文");
  await expect(summary).toContainText("陆三弦");
  expect(errors).toEqual([]);
});

test("live turn streams draft text and shows model thinking", async ({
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
  const runningTurn = {
    turn: 1,
    turn_id: "",
    status: "running",
    started_at: Date.now(),
    last_event_seq: 2,
    step: 1,
    text: "",
    reasoning: "",
  };
  mockSubmit(page, async (body) => {
    const user = userEntry(body.clientMessageId ?? "u1", body.text ?? "", 1);
    mux.emitTranscript([user], {
      active: { ...runningTurn, reasoning: "先找黄蓉，再看郭靖。" },
      latest: { ...runningTurn, reasoning: "先找黄蓉，再看郭靖。" },
      list: { id: picked.session.id, message_count: 1 },
    });
    await new Promise((resolve) => setTimeout(resolve, 500));
    mux.emitTranscript([user], {
      active: {
        ...runningTurn,
        reasoning: "先找黄蓉，再看郭靖。",
        text: "黄蓉\n\n她看重的是心性。",
      },
      latest: {
        ...runningTurn,
        reasoning: "先找黄蓉，再看郭靖。",
        text: "黄蓉\n\n她看重的是心性。",
      },
      list: { id: picked.session.id, message_count: 1 },
    });
    await new Promise((resolve) => setTimeout(resolve, 500));
    mux.emitTranscript(
      [
        user,
        {
          seq: 2,
          turn: 1,
          type: "assistant/message",
          message: {
            role: "assistant",
            content: [
              { type: "reasoning", text: "先找黄蓉，再看郭靖。" },
              { type: "text", text: "黄蓉会喜欢郭靖，因为她看重的是心性。" },
            ],
          },
          turnStatus: "completed",
        },
      ],
      {
        active: null,
        latest: mux.turn("completed", "黄蓉会喜欢郭靖，因为她看重的是心性。", 1),
        list: { id: picked.session.id, message_count: 2 },
      },
    );
  });

  await page.goto(picked.url);
  const composer = page.getByRole("textbox", { name: "输入问题" });
  await composer.fill("黄蓉为什么会喜欢郭靖？");
  await composer.press("Enter");

  const live = page.getByTestId("reasoning-live");
  await expect(live).toBeVisible();
  await expect(live).toContainText("先找黄蓉");
  await expect(page.getByTestId("progress-writing")).toBeVisible();
  const draft = page.locator(".message-assistant");
  await expect(draft.getByText("黄蓉", { exact: true })).toBeVisible();
  await expect(draft.getByText("她看重的是心性。", { exact: true })).toBeVisible();
  await expect(draft.locator(".assistant-content > p")).toHaveCount(2);

  await expect(
    page.getByText("黄蓉会喜欢郭靖，因为她看重的是心性。"),
  ).toBeVisible();
  const note = page.getByTestId("reasoning-note");
  await expect(note).toContainText("思考过程");
  await expect(note).toContainText("10 字");
  await note.getByRole("button").click();
  await expect(note).toContainText("先找黄蓉");
  expect(errors).toEqual([]);
});

test("streaming follows the bottom until the reader scrolls up", async ({
  page,
  request,
}) => {
  const errors = trackErrors(page);
  const picked = await pickSession(request);
  const filler = Array.from({ length: 24 }, (_, index) => index).flatMap(
    (index) => [
      userEntry(`f-u${index}`, `旧问题 ${index}`, index * 2 + 1),
      assistantEntry(
        `旧回答 ${index}。${"内容".repeat(40)}`,
        index * 2 + 2,
        "completed",
        index + 1,
      ),
    ],
  );
  const mux = new MuxMock({
    sessionId: picked.session.id,
    transcript: filler,
    active: null,
    latest: null,
    ask: null,
    list: { id: picked.session.id, message_count: filler.length },
  });
  await mux.install(page);
  const liveTurn = (text: string) => ({
    turn: 99,
    turn_id: "",
    status: "running",
    started_at: Date.now(),
    last_event_seq: 200,
    step: 1,
    text,
    reasoning: "",
  });
  let streamUser: ReturnType<typeof userEntry> | null = null;
  mockSubmit(page, async (body) => {
    streamUser = userEntry(
      body.clientMessageId ?? "u1",
      body.text ?? "",
      filler.length + 1,
    );
    mux.emitTranscript([...filler, streamUser], {
      active: liveTurn("第一段答案。\n\n"),
      list: { id: picked.session.id, message_count: filler.length + 1 },
    });
  });

  await page.goto(picked.url);
  const composer = page.getByRole("textbox", { name: "输入问题" });
  await composer.fill("继续说说");
  await composer.press("Enter");
  await expect(page.getByText("第一段答案。")).toBeVisible();

  const scroller = page.locator(".chat-scroll");
  const distance = () =>
    scroller.evaluate(
      (el) => el.scrollHeight - el.scrollTop - el.clientHeight,
    );
  await expect.poll(distance).toBeLessThan(8);

  await scroller.evaluate((el) => {
    el.scrollTop = Math.max(0, el.scrollHeight - el.clientHeight - 600);
  });
  await page.waitForTimeout(150);
  const pinned = await scroller.evaluate((el) => el.scrollTop);
  expect(pinned).toBeGreaterThan(0);

  mux.emitTranscript([...filler, streamUser!], {
    active: liveTurn(`第一段答案。\n\n${"第二段还在写。".repeat(80)}`),
    list: { id: picked.session.id, message_count: filler.length + 1 },
  });
  await page.waitForTimeout(400);
  const held = await scroller.evaluate((el) => el.scrollTop);
  expect(Math.abs(held - pinned)).toBeLessThan(4);

  await scroller.evaluate((el) => {
    el.scrollTop = el.scrollHeight;
  });
  await page.waitForTimeout(150);
  mux.emitTranscript([...filler, streamUser!], {
    active: liveTurn(
      `第一段答案。\n\n${"第二段还在写。".repeat(80)}\n\n${"第三段也来了。".repeat(60)}`,
    ),
    list: { id: picked.session.id, message_count: filler.length + 1 },
  });
  await expect.poll(distance).toBeLessThan(8);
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
  await expect(page.getByTestId("progress-writing")).toBeVisible();
  await expect(page.getByText("半截回答")).toBeVisible();

  await page.reload();
  await expect(page.getByTestId("progress-writing")).toBeVisible();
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
