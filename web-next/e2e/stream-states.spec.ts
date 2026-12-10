import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

type Book = { id: string };
type Session = { id: string; answered_count?: number };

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
    if (session) return `/books/${book.id}/sessions/${session.id}`;
  }
  test.skip(true, "这本书还没有会话");
  throw new Error("unreachable");
}

type MockEvent = { event: string; data: Record<string, unknown> };

function sseBody(events: MockEvent[]): string {
  return events
    .map(
      (item, index) =>
        `id: ${index + 1}\nevent: ${item.event}\ndata: ${JSON.stringify(
          item.data,
        )}\n\n`,
    )
    .join("");
}

async function mockMessages(
  page: Page,
  responses: MockEvent[][],
): Promise<void> {
  let call = 0;
  await page.route("**/api/sessions/*/messages", async (route) => {
    const events = responses[Math.min(call, responses.length - 1)];
    call += 1;
    await route.fulfill({
      status: 200,
      headers: {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
      },
      body: sseBody(events),
    });
  });
}

function done(answer: string) {
  return {
    event: "done",
    data: {
      answer,
      status: "ok",
      elapsed_ms: 1200,
      usage: {},
      ask: null,
      citations: [],
      turn_id: "mock-turn",
    },
  } satisfies MockEvent;
}

function trackErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  return errors;
}

test("ask card offers options and sends the chosen one", async ({
  page,
  request,
}) => {
  const errors = trackErrors(page);
  await mockMessages(page, [
    [
      { event: "status", data: { message: "在翻书" } },
      {
        event: "done",
        data: {
          answer: "",
          status: "ask",
          elapsed_ms: 800,
          usage: {},
          ask: { question: "你想聊谁？", options: ["张三", "李四"] },
          citations: [],
          turn_id: "ask-turn",
        },
      },
    ],
    [done("张三走进房间，看见桌上有一封信。")],
  ]);
  await page.goto(await pickSession(request));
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

test("cancelled turn shows continuation and can resume", async ({
  page,
  request,
}) => {
  const errors = trackErrors(page);
  await mockMessages(page, [
    [
      { event: "status", data: { message: "在翻书" } },
      { event: "delta", data: { text: "先说到这里" } },
      { event: "cancelled", data: {} },
    ],
    [done("接着说完：信在桌上。")],
  ]);
  await page.goto(await pickSession(request));
  const composer = page.getByRole("textbox", { name: "输入问题" });
  await composer.fill("继续讲");
  await composer.press("Enter");

  await expect(page.getByText("这轮停在这里，要继续吗？")).toBeVisible();
  await page.getByRole("button", { name: "继续", exact: true }).click();
  await expect(page.getByText("接着说完：信在桌上。")).toBeVisible();

  expect(errors).toEqual([]);
});

test("truncated stream resumes with Last-Event-ID", async ({
  page,
  request,
}) => {
  const errors = trackErrors(page);
  let resumeHeader = "";
  await page.route("**/api/sessions/*/messages", async (route) => {
    await route.fulfill({
      status: 200,
      headers: {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
      },
      body: sseBody([
        { event: "status", data: { message: "在翻书" } },
        { event: "delta", data: { text: "前半段，" } },
      ]),
    });
  });
  await page.route("**/api/sessions/*/turns/*/stream", async (route) => {
    resumeHeader = route.request().headers()["last-event-id"] ?? "";
    await route.fulfill({
      status: 200,
      headers: {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
      },
      body: sseBody([
        { event: "delta", data: { text: "后半段。" } },
        done("前半段，后半段。"),
      ]),
    });
  });
  await page.goto(await pickSession(request));
  const composer = page.getByRole("textbox", { name: "输入问题" });
  await composer.fill("讲一段");
  await composer.press("Enter");

  await expect(page.getByText("前半段，后半段。")).toBeVisible({
    timeout: 15_000,
  });
  expect(resumeHeader).toBe("2");

  expect(errors).toEqual([]);
});

test("active turn snapshot reattaches after reload", async ({
  page,
  request,
}) => {
  const errors = trackErrors(page);
  const url = await pickSession(request);
  const sessionId = url.split("/").pop() as string;
  const detail = (await (
    await request.get(`/api/sessions/${sessionId}`)
  ).json()) as {
    session: Record<string, unknown>;
    book: Record<string, unknown>;
  };
  let completed = false;
  const active = {
    turn_id: "refresh-attach-turn",
    question: "刷新后还在吗？",
    status: "running",
    status_text: "在翻书",
    text: "已经写到一半",
    reasoning: "",
    process: [],
    last_event_seq: 4,
    elapsed_ms: 5000,
    started_at: Date.now() - 5000,
    interrupted: false,
  };

  await page.route(
    `**/api/sessions/${sessionId}/projections`,
    async (route) => {
      if (route.request().method() !== "GET") {
        await route.continue();
        return;
      }
      const finalMessages = [
        {
          id: "m1",
          seq: 1,
          role: "user",
          content: active.question,
          turn_id: active.turn_id,
        },
        {
          id: "m2",
          seq: 2,
          role: "assistant",
          content: "已经写到一半，继续写完。",
          turn_id: active.turn_id,
          status: "ok",
          observed_spans: 1,
        },
      ];
      const sessionList = {
        id: sessionId,
        book_id: detail.session.book_id,
        title: active.question,
        message_count: completed ? 2 : 1,
        answered_count: completed ? 1 : 0,
        active_turn_id: completed ? "" : active.turn_id,
        active_question: completed ? "" : active.question,
        active_started_at: completed ? 0 : Date.now() - 5000,
        pending_ask: null,
        status: completed ? "ok" : "running",
        updated_at: Date.now(),
      };
      const latestTurn = {
        ...active,
        status: completed ? "ok" : "running",
        text: completed ? "已经写到一半，继续写完。" : active.text,
      };
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          session: detail.session,
          seq: completed ? 2 : 1,
          book: detail.book,
          projections: {
            transcript: { messages: completed ? finalMessages : [] },
            sessionList,
            activeTurn: completed ? null : active,
            latestTurn,
            pendingAsk: null,
          },
        }),
      });
    },
  );
  await page.route(
    `**/api/sessions/${sessionId}/turns/*/stream`,
    async (route) => {
      completed = true;
      await route.fulfill({
        status: 200,
        headers: {
          "Content-Type": "text/event-stream",
          "Cache-Control": "no-cache",
        },
        body: sseBody([
          { event: "delta", data: { text: "，继续写完。" } },
          done("已经写到一半，继续写完。"),
        ]),
      });
    },
  );

  await page.goto(url);
  await expect(page.getByText("刷新后还在吗？")).toBeVisible();
  await expect(page.getByText("已经写到一半")).toBeVisible();
  await expect(page.getByText(/继续写完/)).toBeVisible();
  await expect(page.getByText("刷新后还在吗？")).toHaveCount(1);

  expect(errors).toEqual([]);
});

test("error event shows a retry action", async ({ page, request }) => {
  const errors = trackErrors(page);
  await mockMessages(page, [
    [
      { event: "status", data: { message: "在翻书" } },
      {
        event: "error",
        data: { message: "模型超时", detail: "provider timeout", kind: "timeout" },
      },
    ],
    [done("重试后的回答。")],
  ]);
  await page.goto(await pickSession(request));
  const composer = page.getByRole("textbox", { name: "输入问题" });
  await composer.fill("再试一次");
  await composer.press("Enter");

  await expect(page.getByText("这次等太久了，可以重试。")).toBeVisible();
  await page.getByRole("button", { name: "重试", exact: true }).click();
  await expect(page.getByText("重试后的回答。")).toBeVisible();

  expect(errors).toEqual([]);
});
