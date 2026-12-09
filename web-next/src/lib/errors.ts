import type { ErrorPayload } from "../types";

export function errorText(payload?: ErrorPayload, fallback = ""): string {
  if (!payload) return fallback || "这次请求失败了。";
  switch (payload.kind) {
    case "deadline":
      return "这轮时间预算用完了。可以重试，或者把问题收窄一点。";
    case "rate_limit":
      return "模型服务现在有点忙，稍等一会儿再试。";
    case "timeout":
      return "这次等太久了，可以重试。";
    case "network":
      return "连接断了，可以重试。";
    case "unavailable":
      return "模型服务暂时不可用，可以重试。";
    case "content_filter":
      return "这次内容被模型过滤了，换个问法试试。";
    case "tool_error":
      return "查原文时出错了，可以重试。";
    default:
      return payload.message || fallback || "这次请求失败了。";
  }
}
