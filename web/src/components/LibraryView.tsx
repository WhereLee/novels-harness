import { useEffect, useRef, useState } from "react";
import type { BookRecord, Health } from "../types";

type Props = {
  books: BookRecord[];
  openingId: string | null;
  loadError: string;
  health: Health | null;
  onOpen: (bookId: string) => void;
  onUpload: (file: File, title: string, author: string) => Promise<void>;
};

const PHASES = [
  "正在读取文本",
  "正在识别章节",
  "正在建立索引",
];

function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024) {
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat("zh-CN").format(value);
}

export default function LibraryView({
  books,
  openingId,
  loadError,
  health,
  onOpen,
  onUpload,
}: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [author, setAuthor] = useState("");
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [phase, setPhase] = useState(PHASES[0]);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!busy) {
      setPhase(PHASES[0]);
      return;
    }
    let index = 0;
    const timer = window.setInterval(() => {
      index = (index + 1) % PHASES.length;
      setPhase(PHASES[index]);
    }, 1600);
    return () => window.clearInterval(timer);
  }, [busy]);

  const chooseFile = (next: File | null) => {
    setError("");
    if (!next) return;
    const name = next.name.toLowerCase();
    if (!name.endsWith(".txt") && !name.endsWith(".md")) {
      setError("先支持 .txt / .md；EPUB 还没做。");
      return;
    }
    if (next.size > 80 * 1024 * 1024) {
      setError("文件超过 80MB。先切小一点再试。");
      return;
    }
    setFile(next);
    setTitle(next.name.replace(/\.(txt|md)$/i, ""));
  };

  const submit = async () => {
    if (!file || busy) return;
    setError("");
    setBusy(true);
    try {
      await onUpload(file, title.trim(), author.trim());
    } catch (exc) {
      const message =
        exc instanceof Error && exc.message !== "Failed to fetch"
          ? exc.message
          : "连不上后端。先确认服务已经启动，再试一次。";
      setError(message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="library">
      <header className="library-header">
        <div>
          <div className="brand">书房</div>
          <div className="brand-sub">BOOK FRIEND</div>
        </div>
        <div className="library-note">一本书，一段能聊下去的对话。</div>
      </header>

      <main className="library-main">
        {health?.api_key_configured === false && (
          <div className="setup-banner">
            <strong>还没配置模型 key。</strong>
            先把 <code>v2/.env</code> 里的 <code>MIMO_API_KEY</code> 填上，再重启服务。
            现在可以先上传，但生成阅读档案和聊天会失败。
          </div>
        )}
        {loadError && <div className="inline-error">{loadError}</div>}
        <section className="intro">
          <h1>把一本书放进来。</h1>
          <p>
            它先读，再和你聊。会上传、切章、做阅读档案；你只需要提问和追问。
          </p>
        </section>

        <section
          className={`dropzone ${dragging ? "is-dragging" : ""} ${
            file ? "has-file" : ""
          }`}
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            chooseFile(event.dataTransfer.files?.[0] ?? null);
          }}
          onClick={() => inputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === " ") {
              inputRef.current?.click();
            }
          }}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".txt,.md,text/plain,text/markdown"
            hidden
            onChange={(event) => chooseFile(event.target.files?.[0] ?? null)}
          />
          {file ? (
            <div className="file-summary">
              <div className="file-name">{file.name}</div>
              <div className="file-meta">
                {formatSize(file.size)} · 点击换一本
              </div>
            </div>
          ) : (
            <>
              <div className="drop-mark">＋</div>
              <div className="drop-title">拖一本书到这里</div>
              <div className="drop-sub">或点击选择 .txt / .md</div>
            </>
          )}
        </section>

        {file && (
          <section className="upload-form">
            <label>
              <span>书名</span>
              <input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="这本书叫什么"
              />
            </label>
            <label>
              <span>作者（可选）</span>
              <input
                value={author}
                onChange={(event) => setAuthor(event.target.value)}
                placeholder="不知道就留空"
              />
            </label>
            <div className="upload-actions">
              <button
                className="btn btn-primary"
                onClick={() => void submit()}
                disabled={busy || !title.trim()}
              >
                {busy ? phase : "开始读这本书"}
              </button>
              {busy && <span className="hint">第一次读一本书，会多等一会儿。</span>}
            </div>
          </section>
        )}

        {error && <div className="inline-error">{error}</div>}

        <section className="shelf">
          <div className="section-head">
            <h2>书架</h2>
            <span>{books.length ? `${books.length} 本` : "还空着"}</span>
          </div>
          {books.length === 0 ? (
            <div className="empty-shelf">
              上传第一本，书房才会亮起来。
            </div>
          ) : (
            <div className="book-list">
              {books.map((book) => (
                <button
                  key={book.id}
                  className="book-row"
                  onClick={() => onOpen(book.id)}
                  disabled={openingId === book.id}
                >
                  <span className="book-spine" />
                  <span className="book-info">
                    <span className="book-title">{book.title}</span>
                    <span className="book-meta">
                      {book.author || "佚名"}
                      {book.chapter_count
                        ? ` · ${book.chapter_count} 节`
                        : ""}
                      {book.char_count
                        ? ` · ${formatNumber(book.char_count)} 字`
                        : ""}
                    </span>
                  </span>
                  <span className={`book-status status-${book.status}`}>
                    {book.status === "ready"
                      ? "可聊"
                      : book.status === "error"
                        ? "有问题"
                        : book.status === "deep_reading"
                          ? "深度阅读"
                          : "在读"}
                  </span>
                </button>
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
