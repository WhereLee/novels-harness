import { describe, expect, it } from "vitest";
import { dropNotice, pickDroppedFile } from "./dropFiles";

function file(name: string): File {
  return new File(["内容"], name, { type: "text/plain" });
}

describe("pickDroppedFile", () => {
  it("returns null for an empty drop", () => {
    const selection = pickDroppedFile([]);
    expect(selection).toEqual({ file: null, extraValid: 0, rejected: [] });
    expect(dropNotice(selection)).toBe("");
  });

  it("takes the first valid file and counts the rest instead of dropping them silently", () => {
    const selection = pickDroppedFile([
      file("第一本.txt"),
      file("第二本.md"),
      file("第三本.txt"),
    ]);
    expect(selection.file?.name).toBe("第一本.txt");
    expect(selection.extraValid).toBe(2);
    expect(selection.rejected).toEqual([]);
    expect(dropNotice(selection)).toBe(
      "一次只能放一本书：已选中「第一本.txt」，其余 2 个文件不会上传。",
    );
  });

  it("skips unsupported files before picking a valid one", () => {
    const selection = pickDroppedFile([
      file("封面.png"),
      file("正文.md"),
      file("备注.pdf"),
    ]);
    expect(selection.file?.name).toBe("正文.md");
    expect(selection.extraValid).toBe(0);
    expect(selection.rejected).toEqual(["封面.png", "备注.pdf"]);
    expect(dropNotice(selection)).toBe("现在只支持 .txt 或 .md。");
  });

  it("reports both the type rule and the extra files", () => {
    const selection = pickDroppedFile([
      file("一.txt"),
      file("二.txt"),
      file("图.png"),
    ]);
    expect(selection.file?.name).toBe("一.txt");
    expect(selection.extraValid).toBe(1);
    expect(selection.rejected).toEqual(["图.png"]);
    expect(dropNotice(selection)).toBe(
      "现在只支持 .txt 或 .md。 一次只能放一本书：已选中「一.txt」，其余 1 个文件不会上传。",
    );
  });

  it("explains a drop with only unsupported files", () => {
    const selection = pickDroppedFile([file("图.png")]);
    expect(selection.file).toBeNull();
    expect(selection.rejected).toEqual(["图.png"]);
    expect(dropNotice(selection)).toBe("现在只支持 .txt 或 .md。");
  });
});
