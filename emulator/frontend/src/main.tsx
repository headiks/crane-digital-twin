import { useEffect, useRef, useState, type CSSProperties } from "react";
import { createRoot } from "react-dom/client";
import { FactoryMap } from "../../../shared/ui/Map";
import { Header, Badge, Notice, fmt } from "../../../shared/ui/Chrome";
import { useLayout, useSocket } from "../../../shared/ui/connection";
import type { MapCrane, Load } from "../../../shared/ui/types";
import "../../../shared/ui/style.css";

interface Crane extends MapCrane {
  x_m: number;
  y_m: number;
  vx: number;
  vy: number;
  load_id: string | null;
  mass_kg: number;
}
interface State {
  cranes: Crane[];
  loads: Load[];
  paused: boolean;
  elapsed: number;
  mqtt_connected: boolean;
  scenario: string;
  scenario_target: string;
}
const scenarios: Record<string, { name: string; description: string }> = {
  ideal: {
    name: "Идеальный датчик",
    description:
      "Координаты и масса передаются без искажений. Оба измерительных модуля работают с заданной частотой.",
  },
  noise: {
    name: "Шум координат",
    description:
      "К показаниям выбранного крана добавляется случайная погрешность. Истинное положение остаётся доступно только здесь.",
  },
  delay: {
    name: "Задержка передачи",
    description:
      "Измерения отправляются с заданной задержкой. Монитор оценивает актуальность по времени измерения, а не получения.",
  },
  drops: {
    name: "Пропуски измерений",
    description:
      "Часть измерений случайно пропускается. После тайм-аута монитор отмечает данные как устаревшие.",
  },
  position_off: {
    name: "Отключить POSITION",
    description:
      "Координаты выбранного крана перестают публиковаться. LOAD продолжает работать.",
  },
  load_off: {
    name: "Отключить LOAD",
    description:
      "Модуль массы выбранного крана отключён. Координаты продолжают передаваться.",
  },
  invalid: {
    name: "Ошибка координаты",
    description:
      "Позиционный модуль передаёт координату вне границ цеха для проверки валидации монитора.",
  },
};
const directions = [
  { name: "X+", x: 1, y: 0, cls: "up", arrow: "↑" },
  { name: "Y−", x: 0, y: -1, cls: "left", arrow: "←" },
  { name: "Y+", x: 0, y: 1, cls: "right", arrow: "→" },
  { name: "X−", x: -1, y: 0, cls: "down", arrow: "↓" },
];

function App() {
  const { layout, error: layoutError } = useLayout();
  const { data, connected, error, setError, send } = useSocket<State>();
  const [active, setActive] = useState("CRANE_01");
  const [scenario, setScenario] = useState("ideal"),
    [target, setTarget] = useState("CRANE_01");
  const [noise, setNoise] = useState(0.08),
    [delay, setDelay] = useState(2),
    [drops, setDrops] = useState(0.6);
  const held = useRef(new Map<string, { cid: string; x: number; y: number; button?: string }>());
  const canMove = connected && data?.paused === false;
  const activeRef = useRef(active);
  activeRef.current = active;
  const [pressed, setPressed] = useState<string[]>([]);
  const flush = () => {
    for (const cid of ["CRANE_01", "CRANE_02"]) {
      const moves = [...held.current.values()].filter((v) => v.cid === cid);
      const x = Math.sign(moves.reduce((s, v) => s + v.x, 0));
      const y = Math.sign(moves.reduce((s, v) => s + v.y, 0));
      send({ action: moves.length ? "move" : "stop", crane_id: cid, x, y });
    }
    setPressed([...held.current.values()].flatMap((move) => move.button ? [move.button] : []));
  };
  const stopAll = () => {
    held.current.clear();
    flush();
  };
  useEffect(() => {
    if (!connected) stopAll();
  }, [connected]);
  useEffect(() => {
    if (data?.paused) stopAll();
  }, [data?.paused]);
  useEffect(() => {
    const keyMap: Record<string, [number, number]> = {
      ArrowUp: [1, 0],
      ArrowDown: [-1, 0],
      ArrowLeft: [0, -1],
      ArrowRight: [0, 1],
    };
    const down = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).matches("input,select,textarea,button"))
        return;
      if (e.key === "1" || e.key === "2") {
        setActive(`CRANE_0${e.key}`);
        return;
      }
      if (e.code === "Space") {
        e.preventDefault();
        stopAll();
        return;
      }
      if (keyMap[e.key]) {
        e.preventDefault();
        if (e.repeat || !canMove) return;
        const [x, y] = keyMap[e.key];
        held.current.set(e.key, { cid: activeRef.current, x, y });
        flush();
      }
    };
    const up = (e: KeyboardEvent) => {
      if (held.current.delete(e.key)) {
        e.preventDefault();
        flush();
      }
    };
    const hidden = () => {
      if (document.hidden) stopAll();
    };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", stopAll);
    document.addEventListener("visibilitychange", hidden);
    const heartbeat = setInterval(() => {
      if (held.current.size) flush();
    }, 200);
    return () => {
      clearInterval(heartbeat);
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      window.removeEventListener("blur", stopAll);
      document.removeEventListener("visibilitychange", hidden);
      stopAll();
    };
  }, [send, canMove]);
  const action = (action: string, cid?: string) =>
    send({ action, crane_id: cid || active });
  return (
    <>
      <Header mode="emulator" connected={connected} />
      <main>
        <div className="page-title">
          <div>
            <h1>Управление кранами</h1>
            <p>Цех № 1 · Два мостовых крана на общих путях</p>
          </div>
          <div className="title-actions">
            <button
              disabled={!connected}
              onClick={() => {
                stopAll();
                action("reset");
              }}
            >
              Сбросить
            </button>
            <button
              className="primary"
              disabled={!connected}
              onClick={() => {
                stopAll();
                action("pause");
              }}
            >
              {data?.paused ? "▶ Продолжить" : "Ⅱ Пауза"}
            </button>
          </div>
        </div>
        {error || layoutError ? (
          <Notice onClose={() => setError("")}>{error || layoutError}</Notice>
        ) : null}
        {!connected ? (
          <Notice>
            Нет связи с эмулятором. Подключение восстанавливается автоматически;
            команды движения сняты.
          </Notice>
        ) : null}
        {data && !data.mqtt_connected ? (
          <Notice>
            Нет связи с MQTT. Эмулятор работает, но монитор не получает новые
            измерения.
          </Notice>
        ) : null}
        {layout ? (
          <div className="workspace emulator-workspace">
            <div className="main-column">
              <FactoryMap
                layout={layout}
                cranes={data?.cranes || []}
                loads={data?.loads || []}
                selected={active}
                onSelect={setActive}
              />
              <div className="summary-strip">
                <div className="summary-item">
                  <div className="metric-label">Расстояние мостов</div>
                  <div className="metric-value">
                    {data ? fmt(data.cranes[1].y_m - data.cranes[0].y_m) : "—"}{" "}
                    <small>м</small>
                  </div>
                  <p>Допустимо от {layout.min_bridge_distance_m} м</p>
                </div>
                <div className="summary-item">
                  <div className="metric-label">Общий груз</div>
                  <div className="metric-value">
                    {data
                      ? fmt(
                          data.cranes.reduce((s, c) => s + c.mass_kg, 0) / 1000,
                          1,
                        )
                      : "—"}{" "}
                    <small>т</small>
                  </div>
                  <p>На двух кранах</p>
                </div>
                <div className="summary-item">
                  <div className="metric-label">Моделирование</div>
                  <div className="metric-value">
                    {data ? fmt(data.elapsed, 1) : "—"} <small>с</small>
                  </div>
                  <p>{data?.paused ? "Приостановлено" : `Шаг ${layout.tick_s * 1000} мс`}</p>
                </div>
              </div>
              <section className="panel sensor-panel">
                <div className="panel-heading">
                  <div>
                    <h2>Виртуальные датчики</h2>
                    <span className="muted">Настройка тестового сценария</span>
                  </div>
                  <Badge
                    status={
                      data?.scenario === "ideal" ? "VALID" : "Тестовый режим"
                    }
                  />
                </div>
                <div className="scenario-body">
                  <div className="form-grid">
                    <label>
                      Сценарий
                      <select
                        aria-label="Сценарий"
                        value={scenario}
                        onChange={(e) => setScenario(e.target.value)}
                      >
                        {Object.entries(scenarios).map(([id, s]) => (
                          <option key={id} value={id}>
                            {s.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Источник
                      <select
                        aria-label="Источник"
                        value={target}
                        onChange={(e) => setTarget(e.target.value)}
                      >
                        <option value="CRANE_01">Кран 01</option>
                        <option value="CRANE_02">Кран 02</option>
                      </select>
                    </label>
                    {scenario === "noise" ? (
                      <label>
                        Погрешность σ, м
                        <input
                          type="number"
                          min="0"
                          max="2"
                          step=".01"
                          value={noise}
                          onChange={(e) => setNoise(Number(e.target.value))}
                        />
                      </label>
                    ) : scenario === "delay" ? (
                      <label>
                        Задержка, с
                        <input
                          type="number"
                          min="0"
                          max="10"
                          step=".1"
                          value={delay}
                          onChange={(e) => setDelay(Number(e.target.value))}
                        />
                      </label>
                    ) : scenario === "drops" ? (
                      <label>
                        Доля пропусков
                        <input
                          type="number"
                          min="0"
                          max="1"
                          step=".1"
                          value={drops}
                          onChange={(e) => setDrops(Number(e.target.value))}
                        />
                      </label>
                    ) : null}
                  </div>
                  <p className="scenario-description">
                    {scenarios[scenario].description}
                  </p>
                  <div className="scenario-status">
                    <span>
                      Сейчас: {scenarios[data?.scenario || "ideal"]?.name} ·{" "}
                      {data?.scenario_target || "CRANE_01"}
                    </span>
                    <span>{layout.sensor_hz} Гц</span>
                  </div>
                  <div>
                    <button
                      disabled={!connected}
                      onClick={() =>
                        send({
                          action: "scenario",
                          crane_id: target,
                          scenario,
                          noise_m: noise,
                          delay_s: delay,
                          drop_rate: drops,
                        })
                      }
                    >
                      Применить сценарий
                    </button>
                  </div>
                </div>
              </section>
            </div>
            <aside className="side-column" aria-label="Пульты управления">
              {layout.cranes.map((spec) => {
                const c = data?.cranes.find((v) => v.id === spec.id);
                const cid = spec.id;
                return (
                  <section
                    className="panel pendant"
                    key={cid}
                    style={{ "--crane-color": spec.color } as CSSProperties}
                  >
                    <div className="crane-heading">
                      <button onClick={() => setActive(cid)}>
                        Кран {cid.slice(-2)}
                        <small>{cid}</small>
                      </button>
                      <Badge
                        status={
                          c?.limited
                            ? "Ограничение"
                            : active === cid
                              ? "Выбран"
                              : "Готов"
                        }
                      />
                    </div>
                    <div className="metrics">
                      <div>
                        <div className="metric-label">Тележка X</div>
                        <div className="metric-value">
                          {fmt(c?.x_m)} <small>м</small>
                        </div>
                      </div>
                      <div>
                        <div className="metric-label">Мост Y</div>
                        <div className="metric-value">
                          {fmt(c?.y_m)} <small>м</small>
                        </div>
                      </div>
                      <div>
                        <div className="metric-label">Масса</div>
                        <div className="metric-value">
                          {fmt(c?.mass_kg, 0)} <small>кг</small>
                        </div>
                      </div>
                    </div>
                    <div className="direction-pad">
                      {directions
                        .slice(0, 2)
                        .map((d) => renderDirection(d, cid))}
                      <button
                        className="stop"
                        aria-label={`Стоп ${cid}`}
                        onClick={() => {
                          for (const [k, v] of held.current)
                            if (v.cid === cid) held.current.delete(k);
                          flush();
                        }}
                      >
                        Стоп
                      </button>
                      {directions.slice(2).map((d) => renderDirection(d, cid))}
                    </div>
                    <p className="hint">
                      Удерживайте кнопку для движения. Клавиши {cid.slice(-1)} и
                      стрелки · пробел — стоп.
                    </p>
                    <div className="load-controls">
                      <p className="hint">Подведите тележку к грузу и нажмите «Взять».</p>
                      <div className="button-row">
                        <button
                          disabled={!connected || !!c?.load_id}
                          onClick={() => action("grab", cid)}
                        >
                          Взять
                        </button>
                        <button
                          disabled={!connected || !c?.load_id}
                          onClick={() => action("release", cid)}
                        >
                          Отпустить
                        </button>
                      </div>
                    </div>
                  </section>
                );
              })}
            </aside>
          </div>
        ) : (
          <div className="loading">Загрузка конфигурации цеха…</div>
        )}
        <footer className="footer">
          <span>
            Программный демонстрационный стенд · Без подключения к оборудованию
          </span>
          <span>Положение X/Y · Без оси Z</span>
        </footer>
      </main>
    </>
  );
  function renderDirection(d: (typeof directions)[number], cid: string) {
    const key = `${cid}:${d.name}`;
    const pointerKey = (id: number) => `${key}:pointer:${id}`;
    const keyboardKey = (keyName: string) => `${key}:keyboard:${keyName}`;
    const move = { cid, x: d.x, y: d.y, button: key };
    const release = (input: string) => {
      if (held.current.delete(input)) flush();
    };
    return (
      <button
        key={key}
        className={`${d.cls} ${pressed.includes(key) ? "held" : ""}`}
        aria-label={`${cid} ${d.name}`}
        disabled={!canMove}
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          e.preventDefault();
          e.currentTarget.setPointerCapture(e.pointerId);
          held.current.set(pointerKey(e.pointerId), move);
          setActive(cid);
          flush();
        }}
        onPointerUp={(e) => release(pointerKey(e.pointerId))}
        onPointerCancel={(e) => release(pointerKey(e.pointerId))}
        onLostPointerCapture={(e) => release(pointerKey(e.pointerId))}
        onKeyDown={(e) => {
          if ((e.key === " " || e.key === "Enter") && !e.repeat) {
            e.preventDefault();
            held.current.set(keyboardKey(e.key), move);
            flush();
          }
        }}
        onKeyUp={(e) => {
          if (e.key === " " || e.key === "Enter") {
            e.preventDefault();
            release(keyboardKey(e.key));
          }
        }}
        onBlur={() => {
          const space = held.current.delete(keyboardKey(" "));
          const enter = held.current.delete(keyboardKey("Enter"));
          if (space || enter) flush();
        }}
      >
        {d.arrow} {d.name}
      </button>
    );
  }
}
createRoot(document.getElementById("root")!).render(<App />);
