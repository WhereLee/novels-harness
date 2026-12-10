export function starterPrompts(angles: string[]): string[] {
  const prompts = angles.slice(0, 3).map((angle) => `聊聊：${angle}`);
  if (prompts.length > 0) return prompts;
  return [
    "这本书里，你最想先聊谁？",
    "哪一段你最先想聊？",
    "这本书最打动你的是什么？",
  ];
}
