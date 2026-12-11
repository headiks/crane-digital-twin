import { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { FactoryMap } from "../../../shared/ui/Map";
import {
  Header,
  Badge,
  Notice,
  fmt,
  timeLabel,
} from "../../../shared/ui/Chrome";
import { useLayout, useSocket } from "../../../shared/ui/connection";
import type {
  MonitorState,
  CraneEvent,
  MonitorCrane,
} from "../../../shared/ui/types";
import "../../../shared/ui/style.css";

interface History {
  start: string;
  end: string;
  measurement_count: number;
  events_truncated: boolean;
  frames: { at: string; state: MonitorState }[];
  events: CraneEvent[];
}
const localInput = (date: Date) =>
  new Date(date.getTime() - date.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 19);
function ageState(
  state: MonitorState | null,
  now: number,
  timeout: number,
  skew: number,
): MonitorCrane[] {
  return (state?.cranes || []).map((c) => {
    const row = { ...c, position: { ...c.position }, load: { ...c.load } };
    for (const module of [row.position, row.load])
      if (
        module.status === "VALID" &&
        module.measured_at &&
        now - Date.parse(module.measured_at) > timeout * 1000
      )
        module.status = "STALE";
    row.synchronized =
      row.position.status === "VALID" &&
      row.load.status === "VALID" &&
      !!row.position.measured_at &&
      !!row.load.measured_at &&
      Math.abs(
        Date.parse(row.position.measured_at) - Date.parse(row.load.measured_at),
      ) <=
        skew * 1000;
    if (!row.synchronized) {
      row.mass_kg = null;
      row.load_attached = null;
    }
    return row;
  });
}
function App() {
  const { layout, error: layoutError } = useLayout();
  const { data, connected, error, setError } = useSocket<MonitorState>();
  const [selected, setSelected] = useState("CRANE_01"),
    [mode, setMode] = useState<"live" | "replay">("live");
  const [start, setStart] = useState(() =>
      localInput(new Date(Date.now() - 5 * 60000)),
    ),
    [end, setEnd] = useState(() => localInput(new Date()));
  const [history, setHistory] = useState<History | null>(null),
    [loading, setLoading] = useState(false),
    [playing, setPlaying] = useState(false),
    [cursor, setCursor] = useState(0),
    [speed, setSpeed] = useState(1),
    [now, setNow] = useState(Date.now()),
    [unit, setUnit] = useState<"kg" | "t">("kg");
  useEffect(() => {
    if (mode !== "live" || connected) return;
    const timer = setInterval(() => setNow(Date.now()), 100);
    return () => clearInterval(timer);
  }, [mode, connected]);
  const atEnd = history !== null && cursor >= Date.parse(history.end);
  useEffect(() => {
    if (!playing || !history || atEnd) return;
    const endTime = Date.parse(history.end);
    let last = performance.now();
    const timer = setInterval(() => {
      const next = performance.now(),
        dt = next - last;
      last = next;
      setCursor((v) => Math.min(endTime, v + dt * speed));
    }, 50);
    return () => clearInterval(timer);
  }, [playing, history, speed, atEnd]);
  const replayState = useMemo(() => {
    if (!history) return null;
    let lo = 0,
      hi = history.frames.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (Date.parse(history.frames[mid].at) <= cursor) lo = mid + 1;
      else hi = mid;
    }
    return lo ? history.frames[lo - 1].state : null;
  }, [history, cursor]);
  const source = mode === "live" ? data : replayState;
  const cranes = ageState(
    source,
    mode === "live" ? (connected && data ? Date.parse(data.server_time) : now) : cursor,
    layout?.stale_timeout_s || 1.5,
    layout?.max_skew_s || 0.5,
  );
  const crane = cranes.find((c) => c.id === selected);
  const events =
    mode === "live"
      ? data?.events || []
      : history?.events
          .filter((e) => Date.parse(e.at) <= cursor)
          .slice()
          .reverse() || [];
  const mapCranes = cranes.map((c) => ({
    id: c.id,
    x_m: c.position.values?.x_m,
    y_m: c.position.values?.y_m,
    mass_kg: c.mass_kg,
    status: c.position.status,
    moving: c.position.moving,
  }));
  async function loadHistory() {
    setLoading(true);
    setError("");
    setPlaying(false);
    setHistory(null);
    try {
      const from = new Date(start);
      const to = new Date(end);
      const duration = to.getTime() - from.getTime();
      if (!(duration > 0 && duration <= 3600000))
        throw Error("Выберите интервал от 1 секунды до 60 минут.");
      const query = new URLSearchParams({ start: from.toISOString(), end: to.toISOString() });
      const response = await fetch(`/api/history?${query}`);
      const result = await response.json();
      if (!response.ok)
        throw Error(
          typeof result.detail === "string"
            ? result.detail
            : "Проверьте интервал времени",
        );
      setHistory(result);
      setCursor(Date.parse(result.start));
      if (!result.frames.length)
        setError(
          "В выбранном интервале нет измерений. Запустите эмулятор и выберите другой интервал.",
        );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось загрузить историю");
    } finally {
      setLoading(false);
    }
  }
  return (
    <>
      <Header mode="monitor" connected={connected} />
      <main>
        <div className="page-title">
          <div>
            <h1>Мониторинг цеха</h1>
            <p>Положение кранов и масса груза по измерениям</p>
          </div>
          <div className="tabs" aria-label="Режим просмотра">
            <button
              className={mode === "live" ? "active" : ""}
              onClick={() => {
                setMode("live");
                setPlaying(false);
              }}
            >
              Live
            </button>
            <button
              className={mode === "replay" ? "active" : ""}
              onClick={() => {
                setMode("replay");
                if (!history && mode === "live") {
                  const endTime = Date.now();
                  setStart(localInput(new Date(endTime - 5 * 60000)));
                  setEnd(localInput(new Date(endTime)));
                }
              }}
            >
              Replay
            </button>
          </div>
        </div>
        {error || layoutError ? (
          <Notice onClose={() => setError("")}>{error || layoutError}</Notice>
        ) : null}
        {mode === "live" && !connected ? (
          <Notice>
            Нет связи с сервером. Последние показания сохраняются и отмечаются
            как устаревшие по тайм-ауту.
          </Notice>
        ) : null}
        {mode === "live" && connected && data && !data.mqtt_connected ? (
          <Notice>
            MQTT недоступен. Ожидание восстановления потока измерений.
          </Notice>
        ) : null}
        {mode === "live" && data && !data.postgres_connected ? (
          <Notice>История временно недоступна: нет связи с PostgreSQL.</Notice>
        ) : null}
        {data?.dropped ? (
          <Notice>
            Переполнение очереди: потеряно {data.dropped} измерений. Проверьте
            доступность базы данных.
          </Notice>
        ) : null}
        {layout ? (
          <div className="workspace">
            <div className="main-column">
              <FactoryMap
                layout={layout}
                cranes={mapCranes}
                loads={source?.loads || []}
                selected={selected}
                onSelect={setSelected}
                live={mode === "live" && connected}
              />
              <div className="summary-strip">
                <div className="summary-item">
                  <div className="metric-label">Режим наблюдения</div>
                  <div className="metric-value">
                    {mode === "live" ? "Live" : "Replay"}
                  </div>
                  <p>
                    {mode === "live"
                      ? "Поток измерений"
                      : "Сохранённая история"}
                  </p>
                </div>
                <div className="summary-item">
                  <div className="metric-label">Свежие координаты</div>
                  <div className="metric-value">
                    {cranes.filter((c) => c.position.status === "VALID").length}{" "}
                    <small>/ 2 крана</small>
                  </div>
                  <p>Тайм-аут {layout.stale_timeout_s} с</p>
                </div>
                <div className="summary-item">
                  <div className="metric-label">Доставка p95</div>
                  <div className="metric-value">
                    {mode === "live" ? fmt(data?.p95_ms, 0) : "—"}{" "}
                    <small>мс</small>
                  </div>
                  <p>От датчика до сервера</p>
                </div>
              </div>
              {mode === "replay" ? (
                <section className="panel">
                  <div className="panel-heading">
                    <div>
                      <h2>Воспроизведение истории</h2>
                      <span className="muted">
                        Местное время · Интервал до 60 минут
                      </span>
                    </div>
                  </div>
                  <div className="replay-body">
                    <div className="replay-form">
                      <label>
                        Начало
                        <input
                          type="datetime-local"
                          step="1"
                          value={start}
                          onChange={(e) => setStart(e.target.value)}
                        />
                      </label>
                      <label>
                        Конец
                        <input
                          type="datetime-local"
                          step="1"
                          value={end}
                          onChange={(e) => setEnd(e.target.value)}
                        />
                      </label>
                      <button
                        className="primary"
                        disabled={loading || !start || !end}
                        onClick={loadHistory}
                      >
                        {loading ? "Загрузка…" : "Загрузить"}
                      </button>
                    </div>
                    {history?.frames.length ? (
                      <>
                        <div className="timeline">
                          <button
                            onClick={() => {
                              if (atEnd) {
                                setCursor(Date.parse(history.start));
                                setPlaying(true);
                              } else {
                                setPlaying((v) => !v);
                              }
                            }}
                          >
                            {atEnd ? "↻ С начала" : playing ? "Ⅱ Пауза" : "▶ Играть"}
                          </button>
                          <input
                            aria-label="Позиция воспроизведения"
                            type="range"
                            min={Date.parse(history.start)}
                            max={Date.parse(history.end)}
                            step="50"
                            value={cursor}
                            onChange={(e) => {
                              setPlaying(false);
                              setCursor(Number(e.target.value));
                            }}
                          />
                          <time>
                            {timeLabel(new Date(cursor).toISOString())}
                          </time>
                          <select
                            aria-label="Скорость воспроизведения"
                            value={speed}
                            onChange={(e) => setSpeed(Number(e.target.value))}
                          >
                            {[0.5, 1, 2, 5, 10].map((n) => (
                              <option key={n} value={n}>
                                {n}×
                              </option>
                            ))}
                          </select>
                        </div>
                        <p className="hint">
                          {history.measurement_count === 0
                            ? "За этот интервал измерений нет. На карте показано последнее известное состояние до начала интервала."
                            : `Измерений за интервал: ${history.measurement_count.toLocaleString("ru-RU")}.`}
                        </p>
                      </>
                    ) : (
                      <p className="hint">
                        Выберите интервал и загрузите сохранённые измерения.
                      </p>
                    )}
                  </div>
                </section>
              ) : null}
              <section className="panel">
                <div className="panel-heading">
                  <div>
                    <h2>Журнал событий</h2>
                    <span className="muted">
                      Движение, груз и качество измерений
                    </span>
                  </div>
                  <span className="muted">
                    {mode === "live"
                      ? "Последние 100 событий"
                      : history?.events_truncated ? "Первые 1000 событий интервала" : "Выбранный интервал"}
                  </span>
                </div>
                <div className="event-list">
                  {events.length ? (
                    events.map((event, i) => (
                      <div className="event-row" key={`${event.at}-${i}`}>
                        <time>{timeLabel(event.at)}</time>
                        <span>Кран {event.crane_id.slice(-2)}</span>
                        <span>{event.message}</span>
                      </div>
                    ))
                  ) : (
                    <div className="empty">
                      Событий пока нет. Они появятся при движении крана, захвате
                      груза или изменении качества данных.
                    </div>
                  )}
                </div>
              </section>
            </div>
            <aside className="side-column monitor-side">
              <section className="panel details">
                <div className="crane-picker">
                  {layout.cranes.map((c) => (
                    <button
                      key={c.id}
                      className={selected === c.id ? "active" : ""}
                      onClick={() => setSelected(c.id)}
                    >
                      Кран {c.id.slice(-2)}
                    </button>
                  ))}
                </div>
                <div className="crane-heading">
                  <h2>{selected}</h2>
                  <Badge status={crane?.position.status || "UNKNOWN"} />
                </div>
                <div className="metrics">
                  <div>
                    <div className="metric-label">Тележка X, м</div>
                    <div className="metric-value">
                      {fmt(crane?.position.values?.x_m)}
                    </div>
                  </div>
                  <div>
                    <div className="metric-label">Мост Y, м</div>
                    <div className="metric-value">
                      {fmt(crane?.position.values?.y_m)}
                    </div>
                  </div>
                  <div>
                    <div className="metric-label">
                      Масса, {unit === "kg" ? "кг" : "т"}
                    </div>
                    <div className="metric-value">
                      {fmt(
                        crane?.mass_kg == null
                          ? null
                          : crane.mass_kg / (unit === "t" ? 1000 : 1),
                        unit === "kg" ? 0 : 2,
                      )}
                    </div>
                  </div>
                </div>
                <p className="status-caption">
                  {!crane || crane.position.status === "UNKNOWN"
                    ? "Ожидание первых измерений"
                    : crane.position.status === "STALE"
                      ? "Последнее известное положение"
                      : crane.position.status === "INVALID"
                        ? "Положение недостоверно"
                        : crane.position.moving
                          ? "Кран движется"
                          : "Кран остановлен"}
                </p>
                <hr />
                <div className="detail-row">
                  <span>Наличие груза</span>
                  <strong>
                    {crane?.load_attached == null
                      ? "—"
                      : crane.load_attached
                        ? "Захвачен"
                        : "Без груза"}
                  </strong>
                </div>
                <div className="detail-row">
                  <span>Единица массы</span>
                  <select
                    aria-label="Единица массы"
                    value={unit}
                    onChange={(e) => setUnit(e.target.value as "kg" | "t")}
                  >
                    <option value="kg">кг</option>
                    <option value="t">т</option>
                  </select>
                </div>
                <div className="detail-row">
                  <span>Согласование X/Y/M</span>
                  <span>
                    {crane?.synchronized ? `В пределах ${fmt(layout.max_skew_s, 1)} с` : "Нет"}
                  </span>
                </div>
                {(["position", "load"] as const).map((module) => (
                  <div className="module-block" key={module}>
                    <div className="status-line">
                      <h3>
                        {module === "position"
                          ? "Позиционный модуль"
                          : "Модуль массы"}
                      </h3>
                      <Badge status={crane?.[module].status || "UNKNOWN"} />
                    </div>
                    <p>Измерение: {timeLabel(crane?.[module].measured_at)}</p>
                    <p>Получено: {timeLabel(crane?.[module].received_at)}</p>
                    {crane?.[module].error ? (
                      <p className="error-text">{crane[module].error}</p>
                    ) : null}
                  </div>
                ))}
                <p className="hint">
                  При потере измерений положение не прогнозируется. Масса
                  показывается только при актуальных и согласованных данных
                  обоих модулей.
                </p>
              </section>
              <section className="panel details">
                <h2>Состояние системы</h2>
                <div className="detail-row">
                  <span>Поток MQTT</span>
                  <Badge status={data?.mqtt_connected ? "VALID" : "UNKNOWN"} />
                </div>
                <div className="detail-row">
                  <span>История PostgreSQL</span>
                  <Badge
                    status={data?.postgres_connected ? "VALID" : "UNKNOWN"}
                  />
                </div>
                <p className="hint">
                  Ошибочных сообщений за сессию: {data?.rejected || 0}
                </p>
              </section>
            </aside>
          </div>
        ) : (
          <div className="loading">Загрузка конфигурации цеха…</div>
        )}
        <footer className="footer">
          <span>Независимый монитор · Только полученные измерения</span>
          <span>Хранение истории 7 дней · Время интерфейса местное</span>
        </footer>
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
