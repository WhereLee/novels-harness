import { requestJson } from "../../api";

export type ModelOption = {
  alias: string;
  name: string;
  provider: string;
  model: string;
  available: boolean;
};

export type ModelsState = {
  current: string;
  models: ModelOption[];
};

let selectTicket = 0;
let selectInFlight: AbortController | null = null;

function superseded(): Error {
  const error = new Error("model switch was superseded");
  error.name = "AbortError";
  return error;
}

export async function listModels(signal?: AbortSignal): Promise<ModelsState> {
  return requestJson<ModelsState>("/api/models", {}, { signal });
}

/**
 * Switch the active model. A newer switch aborts the older request and bumps
 * the ticket, so a late response from an older switch can never overwrite the
 * state of the latest one (the superseded call rejects with an AbortError).
 */
export async function selectModel(alias: string): Promise<ModelsState> {
  selectInFlight?.abort();
  const controller = new AbortController();
  selectInFlight = controller;
  const ticket = ++selectTicket;
  try {
    const state = await requestJson<ModelsState>(
      "/api/models/select",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ alias }),
      },
      { signal: controller.signal },
    );
    if (ticket !== selectTicket) throw superseded();
    return state;
  } finally {
    if (selectInFlight === controller) selectInFlight = null;
  }
}
