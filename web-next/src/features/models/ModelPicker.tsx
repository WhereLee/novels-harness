import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { isAbortError } from "../../lib/errors";
import { listModels, selectModel } from "./modelsApi";

type Props = {
  disabled?: boolean;
};

export function ModelPicker({ disabled = false }: Props) {
  const queryClient = useQueryClient();
  const [error, setError] = useState("");
  const modelsQuery = useQuery({
    queryKey: ["models"],
    queryFn: ({ signal }) => listModels(signal),
    staleTime: 60_000,
  });
  const switching = useMutation({
    mutationFn: (alias: string) => selectModel(alias),
    onSuccess: (data) => {
      setError("");
      queryClient.setQueryData(["models"], data);
    },
    onError: (cause) => {
      // A superseded switch is aborted on purpose; it is not a user-facing error.
      if (isAbortError(cause)) return;
      setError(cause instanceof Error ? cause.message : "切换失败了。");
    },
  });

  const data = modelsQuery.data;
  if (!data) return null;
  const title = error || "下一轮对话起使用所选模型";

  return (
    <label className="model-picker">
      <span className="model-picker-label">模型</span>
      <select
        className="model-select"
        aria-label="切换模型"
        value={data.current}
        disabled={disabled || switching.isPending}
        title={title}
        onChange={(event) => switching.mutate(event.target.value)}
      >
        {data.models.map((model) => (
          <option
            key={model.alias}
            value={model.alias}
            disabled={!model.available}
          >
            {model.name}
            {model.available ? "" : "（未配置）"}
          </option>
        ))}
      </select>
      {error ? (
        <span className="model-picker-error" role="status">
          {error}
        </span>
      ) : null}
    </label>
  );
}
