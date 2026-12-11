import { useRef, useState } from "react";
import type { Layout, MapCrane, Load } from "./types";

export function FactoryMap({
  layout,
  cranes,
  loads = [],
  selected,
  onSelect,
  live = false,
}: {
  layout: Layout;
  cranes: MapCrane[];
  loads?: Load[];
  selected: string;
  onSelect: (id: string) => void;
  live?: boolean;
}) {
  const [zoom, setZoom] = useState(1),
    [pan, setPan] = useState({ x: 0, y: 0 });
  const drag = useRef<{ x: number; y: number; px: number; py: number } | null>(
    null,
  );
  const width = 800,
    height = 240,
    left = 60,
    top = 65;
  const sy = (y: number) => left + (y / layout.length_m) * width;
  const sx = (x: number) =>
    top + ((layout.width_m - x) / layout.width_m) * height;
  return (
    <section className="map-panel" aria-label="План цеха">
      <div className="panel-heading">
        <div>
          <h2>План цеха</h2>
          <span className="muted">
            Вид сверху · {layout.width_m} × {layout.length_m} м
          </span>
        </div>
        <div className="map-tools">
          <button
            aria-label="Уменьшить масштаб"
            onClick={() => setZoom((z) => Math.max(1, z - 0.25))}
          >
            −
          </button>
          <span>{Math.round(zoom * 100)}%</span>
          <button
            aria-label="Увеличить масштаб"
            onClick={() => setZoom((z) => Math.min(3, z + 0.25))}
          >
            +
          </button>
          <button
            onClick={() => {
              setZoom(1);
              setPan({ x: 0, y: 0 });
            }}
          >
            Сброс вида
          </button>
        </div>
      </div>
      <svg
        className="factory-map"
        viewBox="0 0 920 390"
        role="img"
        aria-label="Карта двух кранов: Y вдоль цеха, X поперёк"
        onPointerDown={(e) => {
          if ((e.target as Element).closest("[data-crane]")) return;
          drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y };
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          if (drag.current) {
            const scale = 920 / e.currentTarget.getBoundingClientRect().width;
            setPan({
              x: drag.current.px + (e.clientX - drag.current.x) * scale,
              y: drag.current.py + (e.clientY - drag.current.y) * scale,
            });
          }
        }}
        onPointerUp={() => (drag.current = null)}
        onPointerCancel={() => (drag.current = null)}
      >
        <defs>
          <pattern
            id="grid"
            width={width / 16}
            height={height / 6}
            patternUnits="userSpaceOnUse"
          >
            <path
              d={`M ${width / 16} 0 H 0 V ${height / 6}`}
              fill="none"
              stroke="#d7e1e6"
              strokeWidth=".7"
            />
          </pattern>
          <pattern
            id="hatch"
            width="8"
            height="8"
            patternUnits="userSpaceOnUse"
            patternTransform="rotate(45)"
          >
            <line y2="8" stroke="#cbd7dc" strokeWidth="2" />
          </pattern>
        </defs>
        <g
          transform={`translate(${460 + pan.x} ${195 + pan.y}) scale(${zoom}) translate(-460 -195)`}
        >
          <rect
            x={left}
            y={top}
            width={width}
            height={height}
            rx="2"
            fill="#f8fafb"
            stroke="#c0cdd3"
          />
          <rect
            x={left}
            y={top}
            width={(layout.warehouse_end_m / layout.length_m) * width}
            height={height}
            fill="#e6efee"
          />
          <rect
            x={left}
            y={top}
            width={width}
            height={height}
            fill="url(#grid)"
          />
          <line
            x1={sy(layout.warehouse_end_m)}
            x2={sy(layout.warehouse_end_m)}
            y1={top}
            y2={top + height}
            stroke="#a3b9b4"
            strokeDasharray="5 5"
          />
          <text x={left} y="16" className="zone-label">
            Склад
          </text>
          <text
            x={sy(layout.warehouse_end_m) + 16}
            y="16"
            className="zone-label"
          >
            Производственный участок
          </text>
          {[2, 8, 14, 20].map((x) => (
            <rect
              key={x}
              x={sy(2)}
              y={sx(x) - 13}
              width="140"
              height="26"
              fill="none"
              stroke="#b8ccc7"
              strokeDasharray="4 4"
            />
          ))}
          {layout.areas.map((a) => (
            <g key={a.name}>
              <rect
                x={sy(a.y_m)}
                y={sx(a.x_m + a.width_m)}
                width={(a.length_m / layout.length_m) * width}
                height={(a.width_m / layout.width_m) * height}
                fill="url(#hatch)"
                stroke="#bdcbd2"
              />
              <text
                x={sy(a.y_m) + 8}
                y={sx(a.x_m + a.width_m) + 22}
                className="area-label"
              >
                {a.name}
              </text>
            </g>
          ))}
          {[top - 6, top + height + 6].map((y) => (
            <g key={y}>
              <line
                x1={left - 8}
                x2={left + width + 8}
                y1={y}
                y2={y}
                stroke="#778e9b"
                strokeWidth="4"
              />
              <line
                x1={left - 8}
                x2={left + width + 8}
                y1={y + 4}
                y2={y + 4}
                stroke="#bdc9d0"
              />
            </g>
          ))}
          {Array.from({ length: 9 }, (_, i) => (
            <g key={i}>
              <text
                x={sy((i * layout.length_m) / 8)}
                y={top + height + 35}
                textAnchor="middle"
                className="axis-label"
              >
                {(i * layout.length_m) / 8}
              </text>
            </g>
          ))}
          {Array.from({length: 4}, (_, i) => i * layout.width_m / 3)
            .filter((x) => x <= layout.width_m)
            .map((x) => (
              <text
                key={x}
                x="40"
                y={sx(x) + 5}
                textAnchor="end"
                className="axis-label"
              >
                {x}
              </text>
            ))}
          <text x="14" y="48" className="axis-title">
            X, м
          </text>
          <text x="860" y="365" textAnchor="end" className="axis-title">
            Y, м →
          </text>
          {loads
            .map((l) => (
              <g key={l.id} transform={`translate(${sy(l.y_m)} ${sx(l.x_m)})`}>
                <rect
                  x="-10"
                  y="-10"
                  width="20"
                  height="20"
                  rx="3"
                  fill={l.carrier ? "#cc6528" : "#708393"}
                  stroke="white"
                  strokeWidth="2"
                />
                <path d="M -6 0 H 6 M 0 -6 V 6" stroke="white" />
                <text x="24" y="5" className="load-label">
                  {l.mass_kg / 1000} т
                </text>
              </g>
            ))}
          {cranes
            .filter((c) => c.x_m !== undefined && c.y_m !== undefined)
            .map((c) => {
              const color =
                layout.cranes.find((v) => v.id === c.id)?.color || "#657680";
              const stale = c.status && c.status !== "VALID";
              return (
                <g
                  key={c.id}
                  data-crane={c.id}
                  role="button"
                  tabIndex={0}
                  aria-label={`Выбрать ${c.id}`}
                  onClick={() => onSelect(c.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      onSelect(c.id);
                    }
                  }}
                  className={`map-crane ${live && !stale ? "smooth" : ""}`}
                  style={{
                    transform: `translateX(${sy(c.y_m!)}px)`,
                    opacity: stale ? 0.5 : 1,
                  }}
                >
                  {selected === c.id ? (
                    <rect
                      x="-22"
                      y={top - 17}
                      width="44"
                      height={height + 34}
                      rx="8"
                      fill={color}
                      opacity=".09"
                    />
                  ) : null}
                  <rect
                    x="-8"
                    y={top - 12}
                    width="16"
                    height={height + 24}
                    rx="3"
                    fill={color}
                  />
                  <line
                    x1="-2"
                    x2="-2"
                    y1={top}
                    y2={top + height}
                    stroke="white"
                    opacity=".4"
                  />
                  <rect
                    x="-15"
                    y={top - 12}
                    width="30"
                    height="10"
                    rx="2"
                    fill={color}
                  />
                  <rect
                    x="-15"
                    y={top + height + 2}
                    width="30"
                    height="10"
                    rx="2"
                    fill={color}
                  />
                  <g
                    className={live && !stale ? "trolley smooth" : "trolley"}
                    style={{ transform: `translateY(${sx(c.x_m!)}px)` }}
                  >
                    <rect
                      x="-17"
                      y="-16"
                      width="34"
                      height="32"
                      rx="5"
                      fill="white"
                      stroke={color}
                      strokeWidth="3"
                    />
                    <circle r="6" fill={color} />
                    {c.mass_kg ? (
                      <rect
                        x="-10"
                        y="20"
                        width="20"
                        height="15"
                        rx="2"
                        fill={color}
                      />
                    ) : null}
                  </g>
                  <rect
                    x="-35"
                    y={top - 39}
                    width="70"
                    height="23"
                    rx="4"
                    fill={color}
                  />
                  <text
                    y={top - 23}
                    textAnchor="middle"
                    fill="white"
                    fontSize="13"
                    fontWeight="700"
                  >
                    Кран {c.id.slice(-2)}
                  </text>
                </g>
              );
            })}
        </g>
      </svg>
      <div className="map-legend">
        <span>
          <i className="legend-line teal" />
          Кран 01
        </span>
        <span>
          <i className="legend-line orange" />
          Кран 02
        </span>
        <span>Минимальный зазор {layout.min_bridge_distance_m} м</span>
        <span className="map-hint">Перетаскивайте карту для обзора</span>
      </div>
    </section>
  );
}
