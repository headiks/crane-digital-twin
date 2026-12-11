export type Quality = "VALID" | "STALE" | "INVALID" | "UNKNOWN";
export interface Layout {
  name: string;
  width_m: number;
  length_m: number;
  warehouse_end_m: number;
  min_bridge_distance_m: number;
  stale_timeout_s: number;
  max_skew_s: number;
  tick_s: number;
  sensor_hz: number;
  cranes: { id: string; color: string }[];
  areas: {
    name: string;
    x_m: number;
    y_m: number;
    width_m: number;
    length_m: number;
  }[];
}
export interface MapCrane {
  id: string;
  x_m?: number;
  y_m?: number;
  mass_kg?: number | null;
  status?: Quality;
  moving?: boolean;
  limited?: boolean;
}
export interface Load {
  id: string;
  name: string;
  mass_kg: number;
  x_m: number;
  y_m: number;
  carrier: string | null;
}
export interface Module {
  status: Quality;
  values?: {
    x_m?: number;
    y_m?: number;
    mass_kg?: number;
    load_attached?: boolean;
  };
  measured_at?: string;
  received_at?: string;
  error?: string;
  moving?: boolean;
  sequence?: number;
}
export interface MonitorCrane {
  id: string;
  position: Module;
  load: Module;
  mass_kg: number | null;
  load_attached: boolean | null;
  synchronized: boolean;
}
export interface CraneEvent {
  crane_id: string;
  kind: string;
  message: string;
  at: string;
}
export interface MonitorState {
  cranes: MonitorCrane[];
  loads?: Load[];
  server_time: string;
  mqtt_connected?: boolean;
  postgres_connected?: boolean;
  events?: CraneEvent[];
  p95_ms?: number | null;
  rejected?: number;
  dropped?: number;
}
