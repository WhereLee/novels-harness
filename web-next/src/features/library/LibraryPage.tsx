import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type DragEvent } from "react";
import { useNavigate } from "react-router-dom";
import { listBooks, uploadBook } from "../../api";
import type { BookRecord } from "../../types";
import { formatCount } from "../../lib/format";
import { Modal } from "../../ui/Modal";
import { ArrowUpRightIcon, PlusIcon } from "../../ui/icons";
import { dropNotice, pickDroppedFile, ACCEPTED_BOOK_PATTERN } from "./dropFiles";

function fileTitle(file: File): string {
  return file.name.replace(/\.(txt|md)$/i, "").trim() || "未命名";
}

function statusLabel(status: BookRecord["status"]): string {
  switch (status) {
    case "ready":
      return "可聊";
    case "processing":
      return "解析中";
    case "profiling":
      return "生成档案";
    case "error":
      return "处理失败";
    default:
      return status;
  }
}

export function LibraryPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [author, setAuthor] = useState("");
  const [isOver, setIsOver] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [dropMessage, setDropMessage] = useState("");

  const books = useQuery({
    queryKey: ["books"],
    queryFn: ({ signal }) => listBooks(signal),
  });

  const upload = useMutation({
    mutationFn: async () => {
      if (!pendingFile) throw new Error("还没有选择文件");
      return uploadBook(pendingFile, title.trim(), author.trim());
    },
    onSuccess: (book) => {
      setPendingFile(null);
      setUploadError("");
      setDropMessage("");
      void queryClient.invalidateQueries({ queryKey: ["books"] });
      navigate(`/books/${book.id}`);
    },
    onError: (error) => {
      setUploadError(
        error instanceof Error ? error.message : "上传失败了，再试一次。",
      );
    },
  });

  const chooseFile = (file: File | undefined) => {
    if (!file) return;
    if (!ACCEPTED_BOOK_PATTERN.test(file.name)) {
      setUploadError("现在只支持 .txt 或 .md。");
      return;
    }
    setUploadError("");
    setDropMessage("");
    setPendingFile(file);
    setTitle(fileTitle(file));
    setAuthor("");
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsOver(false);
    const selection = pickDroppedFile(event.dataTransfer.files);
    const notice = dropNotice(selection);
    if (selection.file) {
      chooseFile(selection.file);
      setDropMessage(notice);
      return;
    }
    setDropMessage("");
    if (notice) setUploadError(notice);
  };

  const items = books.data ?? [];
  const hasBooks = items.length > 0;

  return (
    <main className="library-page">
      <section className="library-intro">
        <div>
          <p className="library-kicker">Book Friend / 书房</p>
          <h1 className="library-title">
            {hasBooks ? "继续读，继续聊。" : "把一本书放进来。"}
          </h1>
          <p className="library-lede">
            {hasBooks
              ? "书已经在这里了。接着上次的话题，或者换一个人物重新开始。"
              : "它先读，再和你聊。会上传、切章、做阅读档案；你只需要提问和追问。"}
          </p>
        </div>

        {hasBooks ? (
          <div className="library-upload">
            <p className="library-upload-title">再放一本</p>
            <p className="library-upload-copy">
              拖入 .txt / .md，或者选择文件。原来那本不会被动到。
            </p>
            <div className="library-upload-actions">
              <button
                className="ghost-button"
                onClick={() => inputRef.current?.click()}
              >
                <PlusIcon width={14} height={14} />
                选择文件
              </button>
            </div>
          </div>
        ) : null}
      </section>

      {hasBooks ? (
        <section className="library-shelf" aria-label="书架">
          <div className="shelf-head">
            <h2 className="shelf-title">书架</h2>
            <span className="shelf-count">{items.length} 本</span>
          </div>
          <div className="shelf-list">
            {items.map((book) => (
              <button
                key={book.id}
                className="book-row"
                onClick={() => navigate(`/books/${book.id}`)}
              >
                <div className="book-row-main">
                  <div className="book-row-title">{book.title}</div>
                  <div className="book-row-meta">
                    <span>{book.author || "作者未填"}</span>
                    <span>{book.chapter_count} 节</span>
                    <span>{formatCount(book.char_count)} 字</span>
                  </div>
                </div>
                <span
                  className={`book-row-status is-${book.status}`}
                  aria-label={`状态：${statusLabel(book.status)}`}
                >
                  {statusLabel(book.status)}
                </span>
                <span className="book-row-arrow" aria-hidden="true">
                  <ArrowUpRightIcon width={16} height={16} />
                </span>
              </button>
            ))}
          </div>
        </section>
      ) : (
        <section className="library-empty">
          <h2 className="library-empty-title">一本书，一段能聊下去的对话。</h2>
          <p className="library-empty-copy">
            先把正文放进来。上传后会自动切章、生成阅读档案；不需要先写笔记。
          </p>
          <div
            className={`upload-dropzone ${isOver ? "is-over" : ""}`}
            onDragOver={(event) => {
              event.preventDefault();
              setIsOver(true);
            }}
            onDragLeave={() => setIsOver(false)}
            onDrop={onDrop}
            onClick={() => inputRef.current?.click()}
            role="button"
            tabIndex={0}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") {
                inputRef.current?.click();
              }
            }}
          >
            <span className="upload-plus">
              <PlusIcon width={16} height={16} />
            </span>
            <span className="upload-title">拖一本书到这里</span>
            <span className="upload-copy">或点击选择 .txt / .md</span>
          </div>
        </section>
      )}

      {uploadError && !pendingFile ? (
        <p className="upload-status is-error">{uploadError}</p>
      ) : null}

      {dropMessage && !pendingFile && !uploadError ? (
        <p className="upload-status" role="status">
          {dropMessage}
        </p>
      ) : null}

      {books.isError ? (
        <p className="upload-status is-error">
          {books.error instanceof Error
            ? books.error.message
            : "书架读取失败。"}
        </p>
      ) : null}

      <input
        ref={inputRef}
        type="file"
        accept=".txt,.md,text/plain,text/markdown"
        className="sr-only"
        aria-label="选择书稿文件"
        onChange={(event) => {
          chooseFile(event.target.files?.[0]);
          event.target.value = "";
        }}
      />

      <Modal
        open={Boolean(pendingFile)}
        onOpenChange={(open) => {
          if (!open && !upload.isPending) {
            setPendingFile(null);
            setUploadError("");
            setDropMessage("");
          }
        }}
        title="放进来的是哪本书？"
        description={
          pendingFile
            ? `${pendingFile.name} · ${Math.max(
                1,
                Math.round(pendingFile.size / 1024),
              )} KB`
            : undefined
        }
      >
        <div className="form-stack">
          <label className="field-label">
            书名
            <input
              className="field-input"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="例如：射雕英雄传"
              autoFocus
            />
          </label>
          <label className="field-label">
            作者（可选）
            <input
              className="field-input"
              value={author}
              onChange={(event) => setAuthor(event.target.value)}
              placeholder="例如：金庸"
            />
          </label>
          {uploadError ? (
            <p className="upload-status is-error">{uploadError}</p>
          ) : dropMessage ? (
            <p className="upload-status" role="status">
              {dropMessage}
            </p>
          ) : null}
        </div>
        <div className="form-actions">
          <button
            className="ghost-button"
            onClick={() => setPendingFile(null)}
            disabled={upload.isPending}
          >
            取消
          </button>
          <button
            className="primary-button"
            onClick={() => upload.mutate()}
            disabled={!title.trim() || upload.isPending}
          >
            {upload.isPending ? "正在读…" : "开始读"}
          </button>
        </div>
      </Modal>
    </main>
  );
}
