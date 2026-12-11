import type { ReactNode } from "react";
export function Header({
  mode,
  connected,
}: {
  mode: "emulator" | "monitor";
  connected: boolean;
}) {
  return (
    <header className="app-header">
      <a className="brand" href="/" aria-label="Крановый стенд">
        <svg viewBox="0 0 36 36" width="34" height="34" aria-hidden="true">
          <path
            d="M5 30V6h26v24M3 10h30M18 10v13m-4 0a4 4 0 1 0 8 0"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.5"
          />
        </svg>
        <span>
          Крановый стенд<small>Цифровой двойник предприятия</small>
        </span>
      </a>
      <nav aria-label="Приложения">
        <a
          className={mode === "emulator" ? "current" : ""}
          href={`http://${location.hostname}:5173`}
        >
          Эмулятор
        </a>
        <a
          className={mode === "monitor" ? "current" : ""}
          href={`http://${location.hostname}:5174`}
        >
          Мониторинг
        </a>
      </nav>
      <span className={`connection ${connected ? "online" : "offline"}`}>
        <i />
        {connected ? "Сервер подключён" : "Нет связи с сервером"}
      </span>
    </header>
  );
}
export function Badge({ status }: { status: string }) {
  const labels: Record<string, string> = {
    VALID: "Актуально",
    STALE: "Устарело",
    INVALID: "Ошибка",
    UNKNOWN: "Нет данных",
  };
  return (
    <span className={`badge ${status.toLowerCase()}`}>
      {labels[status] || status}
    </span>
  );
}
export function Notice({
  children,
  onClose,
}: {
  children: ReactNode;
  onClose?: () => void;
}) {
  return (
    <div className="notice" role="alert">
      {children}
      {onClose ? (
        <button onClick={onClose} aria-label="Закрыть сообщение">
          ×
        </button>
      ) : null}
    </div>
  );
}
export const fmt = (v: number | null | undefined, d = 2) =>
  v == null
    ? "—"
    : v.toLocaleString("ru-RU", {
        minimumFractionDigits: d,
        maximumFractionDigits: d,
      });
export const timeLabel = (value?: string) =>
  value ? new Date(value).toLocaleTimeString("ru-RU", { hour12: false }) : "—";
