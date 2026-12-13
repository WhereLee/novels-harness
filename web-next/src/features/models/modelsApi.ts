async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail: string;
    try {
      const data = (await response.json()) as { detail?: string };
      detail = String(data.detail || "");
    } catch {
      detail = "";
    }
    throw new Error(detail || response.statusText || `请求失败（${response.status}）`);
  }
  return (await response.json()) as T;
}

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

export async function listModels(): Promise<ModelsState> {
  return readJson<ModelsState>(await fetch("/api/models"));
}

export async function selectModel(alias: string): Promise<ModelsState> {
  return readJson<ModelsState>(
    await fetch("/api/models/select", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ alias }),
    }),
  );
}
