import { useEffect, useRef, useState } from "react";
import { THEME } from "../data/mockData";
import { useI18n } from "../i18n";

// Basit global toast (popup bildirim) sistemi: showNotice() herhangi bir
// bileşenden çağrılabilir; ToastHost App'te bir kez monte edilir ve bildirimleri
// sağ alt köşede yığın halinde gösterip ~4,5 saniye sonra kendiliğinden kaldırır.
// Sayfa içinde kalıcı durum göstergesi gereken satırlar (role="status") Toast'a
// dönüştürülmez; yalnız tek seferlik uyarılar popup olur.

export interface NoticeItem {
  id: number;
  text: string;
  kind: "info" | "error";
}

let nextId = 1;
type Listener = (item: NoticeItem) => void;
const listeners = new Set<Listener>();

/** Popup bildirim göster. kind="error" kırmızı vurgu kullanır. */
export function showNotice(text: string, kind: NoticeItem["kind"] = "info") {
  const item: NoticeItem = { id: nextId++, text, kind };
  listeners.forEach((fn) => fn(item));
}

const TOAST_LIFETIME_MS = 4500;
const MAX_VISIBLE = 4;

export function ToastHost() {
  const { t } = useI18n();
  const [items, setItems] = useState<NoticeItem[]>([]);
  // E8: bildirim zamanlayıcıları ref Map'te tutulur; bileşen unmount olduğunda
  // bekleyen setTimeout'lar temizlenir (montajdan çıkmış bileşende setState olmaz).
  const timers = useRef(new Map<number, number>());

  // Bildirim üzerine gelinince/seçim yapılırken kapanma durur; imleç ayrılınca yeniden başlar.
  const cancelTimer = (id: number) => {
    const handle = timers.current.get(id);
    if (handle !== undefined) window.clearTimeout(handle);
    timers.current.delete(id);
  };
  const schedule = (id: number) => {
    cancelTimer(id);
    timers.current.set(
      id,
      window.setTimeout(() => {
        timers.current.delete(id);
        setItems((prev) => prev.filter((x) => x.id !== id));
      }, TOAST_LIFETIME_MS),
    );
  };
  const copy = (text: string) => void navigator.clipboard?.writeText(text).catch(() => undefined);

  useEffect(() => {
    const onNotice: Listener = (item) => {
      // Fazla bildirim birikirse en eskisini düşür (en fazla MAX_VISIBLE görünür).
      setItems((prev) => {
        const next = [...prev, item];
        return next.length > MAX_VISIBLE ? next.slice(next.length - MAX_VISIBLE) : next;
      });
      schedule(item.id);
    };
    listeners.add(onNotice);
    return () => {
      listeners.delete(onNotice);
      timers.current.forEach((handle) => window.clearTimeout(handle));
      timers.current.clear();
    };
  }, []);

  const dismiss = (id: number) => setItems((prev) => prev.filter((x) => x.id !== id));

  if (!items.length) return null;
  return (
    <div
      aria-live="polite"
      style={{ position: "fixed", right: 20, bottom: 20, zIndex: 1200, display: "flex", flexDirection: "column", gap: 8, maxWidth: 380 }}
    >
      {items.map((item) => (
        <div
          key={item.id}
          role="status"
          className="arena-toast"
          onMouseEnter={() => cancelTimer(item.id)}
          onMouseLeave={() => { if (!window.getSelection()?.toString()) schedule(item.id); }}
          style={{
            display: "flex",
            alignItems: "flex-start",
            gap: 10,
            backgroundColor: THEME.panel,
            border: `1px solid ${THEME.line}`,
            borderLeft: `3px solid ${item.kind === "error" ? THEME.red : "var(--accent-amber-ink)"}`,
            borderRadius: 10,
            padding: "10px 12px",
            boxShadow: "0 8px 24px rgba(0, 0, 0, 0.25)",
            fontSize: 12.5,
            color: THEME.text,
            lineHeight: 1.5,
            userSelect: "text",
            cursor: "text",
          }}
        >
          <span aria-hidden="true" style={{ flexShrink: 0 }}>{item.kind === "error" ? "⚠️" : "ℹ️"}</span>
          <span style={{ flex: 1, minWidth: 0, overflowWrap: "anywhere" }}>{item.text}</span>
          <button
            type="button"
            aria-label={t("Kopyala")}
            title={t("Kopyala")}
            onClick={() => copy(item.text)}
            style={{ background: "none", border: 0, color: THEME.muted, cursor: "pointer", fontSize: 12, lineHeight: 1, padding: 2, flexShrink: 0 }}
          >
            ⧉
          </button>
          <button
            type="button"
            aria-label={t("Kapat")}
            title={t("Kapat")}
            onClick={() => dismiss(item.id)}
            style={{ background: "none", border: 0, color: THEME.muted, cursor: "pointer", fontSize: 12, lineHeight: 1, padding: 2, flexShrink: 0 }}
          >
            ✕
          </button>
        </div>
      ))}
    </div>
  );
}
