import { useCallback, useEffect, useState } from "react";
import { getBook, getHealth, listBooks, uploadBook } from "./api";
import type { BookDetail, BookRecord, Health } from "./types";
import ChatView from "./components/ChatView";
import LibraryView from "./components/LibraryView";
import { readSurfaceMode } from "./lib/surface";

export default function App() {
  const [books, setBooks] = useState<BookRecord[]>([]);
  const [activeBook, setActiveBook] = useState<BookDetail | null>(null);
  const [openingId, setOpeningId] = useState<string | null>(null);
  const [loadError, setLoadError] = useState("");
  const [health, setHealth] = useState<Health | null>(null);
  const [surfaceMode] = useState(() => readSurfaceMode());

  const refreshBooks = useCallback(async () => {
    try {
      setBooks(await listBooks());
      setLoadError("");
    } catch {
      setBooks([]);
      setLoadError("连不上书房后端。先确认服务已经启动。");
    }
  }, []);

  useEffect(() => {
    void refreshBooks();
    void getHealth()
      .then(setHealth)
      .catch(() => {
        // The shelf error already explains that the backend is unreachable.
      });
  }, [refreshBooks]);

  useEffect(() => {
    if (!activeBook || activeBook.book.status === "ready") return;
    const bookId = activeBook.book.id;
    const timer = window.setInterval(async () => {
      try {
        const detail = await getBook(bookId);
        setActiveBook(detail);
        setBooks((current) =>
          current.map((book) =>
            book.id === detail.book.id ? detail.book : book,
          ),
        );
      } catch {
        // keep the current state; user can retry from the shelf
      }
    }, 1400);
    return () => window.clearInterval(timer);
  }, [activeBook, activeBook?.book.id, activeBook?.book.status]);

  const openBook = async (bookId: string) => {
    setOpeningId(bookId);
    try {
      const detail = await getBook(bookId);
      setActiveBook(detail);
    } catch {
      setLoadError("打不开这本书。可以回书架重试。");
    } finally {
      setOpeningId(null);
    }
  };

  const handleUpload = async (
    file: File,
    title: string,
    author: string,
  ) => {
    const record = await uploadBook(file, title, author);
    setBooks((current) => [record, ...current]);
    const detail = await getBook(record.id);
    setActiveBook(detail);
  };

  if (activeBook) {
    return (
      <ChatView
        detail={activeBook}
        labMode={surfaceMode === "lab"}
        onBack={() => {
          setActiveBook(null);
          void refreshBooks();
        }}
      />
    );
  }

  return (
    <LibraryView
      books={books}
      openingId={openingId}
      loadError={loadError}
      health={health}
      onOpen={openBook}
      onUpload={handleUpload}
    />
  );
}
