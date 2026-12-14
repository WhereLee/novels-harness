import { describe, expect, it } from "vitest";
import contract from "../../../docs/harness-v1/V1-06-contract.json";
import {
  BASE_PROJECTION_KEYS,
  ERROR_CODES,
  EXTENSION_PROJECTION_KEYS,
  PROJECTION_KEYS,
  ProtocolViolation,
  decodeServerFrame,
  encodeClientFrame,
  type ClientFrame,
  type ItemFrame,
  type OpenFrame,
} from "./contract";
import { ProjectionStore } from "./store";
import { assistantEntry, userEntry } from "./testing";

type Fixture = {
  contractVersion: number;
  projections: Record<string, { stateVersion: number; viewSchema: string }>;
  frames: { client: unknown[]; server: unknown[] };
  errors: string[];
};

const fixture = contract as unknown as Fixture;

describe("V1-06 contract fixture", () => {
  it("matches the client constants", () => {
    expect(Object.keys(fixture.projections).sort()).toEqual(
      [...BASE_PROJECTION_KEYS].sort(),
    );
    expect([...PROJECTION_KEYS].sort()).toEqual(
      [...BASE_PROJECTION_KEYS, ...EXTENSION_PROJECTION_KEYS].sort(),
    );
    expect([...fixture.errors].sort()).toEqual([...ERROR_CODES].sort());
  });

  it("decodes every fixture server frame", () => {
    const frames = fixture.frames.server.map((frame) => decodeServerFrame(frame));
    expect(frames.map((frame) => frame.type)).toEqual([
      "open",
      "item",
      "end",
      "error",
    ]);
    const open = frames[0] as OpenFrame;
    expect(open.generation).toBe(1);
    expect(open.seq).toBe(4);
    expect(open.snapshot.projections.transcript?.stateVersion).toBe(2);
    const item = frames[1] as ItemFrame;
    expect(item.seq).toBe(5);
    expect(item.patches[0].key).toBe("transcript");
  });

  it("round-trips the fixture client frames", () => {
    for (const raw of fixture.frames.client) {
      const frame = raw as ClientFrame;
      expect(JSON.parse(encodeClientFrame(frame))).toEqual(raw);
    }
  });

  it("applies the fixture snapshot and item to the store", () => {
    const store = new ProjectionStore("contract-session");
    store.proposeBaseline(fixture.frames.server[0] as OpenFrame);
    store.acceptBaseline();
    expect(store.getState().status).toBe("live");
    expect(store.getState().cursor).toBe(4);
    const transcript = store.getState().rows.transcript?.value as {
      messages: unknown[];
    };
    expect(transcript.messages).toHaveLength(2);

    const item = decodeServerFrame(fixture.frames.server[1]) as ItemFrame;
    expect(store.applyItem(item)).toBe("applied");
    expect(store.getState().cursor).toBe(5);
    expect(
      (store.getState().rows.transcript?.value as { messages: unknown[] })
        .messages,
    ).toHaveLength(0);
  });

  it("rejects frames outside the contract", () => {
    const open = fixture.frames.server[0] as Record<string, unknown>;
    const snapshot = open.snapshot as Record<string, unknown>;
    const projections = snapshot.projections as Record<string, unknown>;

    expect(() =>
      decodeServerFrame({
        ...open,
        snapshot: {
          ...snapshot,
          projections: {
            ...projections,
            unknown: { key: "unknown", stateVersion: 1, viewSchema: "x", value: 1 },
          },
        },
      }),
    ).toThrow(ProtocolViolation);

    expect(() =>
      decodeServerFrame({
        type: "item",
        streamId: "st1",
        generation: 1,
        seq: 5,
        patches: [{ key: "transcript", stateVersion: 2, viewSchema: "t" }],
      }),
    ).toThrow(/missing its value/);

    expect(() =>
      decodeServerFrame({
        type: "error",
        streamId: "st1",
        generation: 1,
        error: { code: "NOPE", message: "x" },
      }),
    ).toThrow(/unknown error code/);

    expect(() =>
      decodeServerFrame({
        ...open,
        generation: -1,
      }),
    ).toThrow(ProtocolViolation);
  });
});

describe("error frame defaults", () => {
  it("defaults streamId and generation together for connection-level errors", () => {
    const frame = decodeServerFrame({
      type: "error",
      error: { code: "ACCESS_DENIED", message: "denied" },
    });
    expect(frame).toEqual({
      type: "error",
      streamId: "",
      generation: 0,
      error: { code: "ACCESS_DENIED", message: "denied" },
    });
  });

  it("keeps explicit streamId and generation when the server sends them", () => {
    const frame = decodeServerFrame({
      type: "error",
      streamId: "st1",
      generation: 3,
      error: { code: "STALE_CURSOR", message: "ahead" },
    });
    expect(frame.type).toBe("error");
    if (frame.type !== "error") throw new Error("expected error frame");
    expect(frame.streamId).toBe("st1");
    expect(frame.generation).toBe(3);
  });

  it("still rejects a present-but-invalid generation or streamId", () => {
    expect(() =>
      decodeServerFrame({
        type: "error",
        streamId: "st1",
        generation: 1.5,
        error: { code: "ACCESS_DENIED", message: "x" },
      }),
    ).toThrow(/generation must be an integer/);
    expect(() =>
      decodeServerFrame({
        type: "error",
        streamId: 7,
        generation: 1,
        error: { code: "ACCESS_DENIED", message: "x" },
      }),
    ).toThrow(/error\.streamId must be a string/);
  });
});

describe("fixture-shaped patches", () => {
  it("accepts a full-shape transcript.v2 patch", () => {
    const store = new ProjectionStore("s1");
    store.proposeBaseline({
      type: "open",
      streamId: "st1",
      generation: 1,
      seq: 1,
      snapshot: {
        contractVersion: 1,
        sessionId: "s1",
        seq: 1,
        header: {},
        projections: {
          transcript: {
            key: "transcript",
            stateVersion: 2,
            viewSchema: "transcript.v2",
            value: { messages: [userEntry(1, "hi")] },
          },
        },
      },
    });
    store.acceptBaseline();
    const result = store.applyItem({
      type: "item",
      streamId: "st1",
      generation: 1,
      seq: 2,
      patches: [
        {
          key: "transcript",
          stateVersion: 2,
          viewSchema: "transcript.v2",
          value: { messages: [userEntry(1, "hi"), assistantEntry(2, "hello")] },
        },
      ],
    });
    expect(result).toBe("applied");
    const messages = (
      store.getState().rows.transcript?.value as { messages: unknown[] }
    ).messages;
    expect(messages).toHaveLength(2);
  });
});
