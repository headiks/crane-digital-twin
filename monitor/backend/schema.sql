CREATE TABLE IF NOT EXISTS cranes (
    id text PRIMARY KEY, configuration jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS devices (
    id text PRIMARY KEY, crane_id text NOT NULL REFERENCES cranes(id), module text NOT NULL
);
CREATE TABLE IF NOT EXISTS telemetry_raw (
    id bigserial PRIMARY KEY, device_id text, sequence bigint,
    measured_at timestamptz, received_at timestamptz NOT NULL,
    source text, quality text NOT NULL, topic text NOT NULL,
    payload jsonb NOT NULL, error text, snapshot jsonb NOT NULL,
    UNIQUE(device_id, sequence)
);
CREATE INDEX IF NOT EXISTS telemetry_received_idx ON telemetry_raw(received_at, id);
CREATE TABLE IF NOT EXISTS crane_state (
    crane_id text PRIMARY KEY REFERENCES cranes(id), state jsonb NOT NULL, updated_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS crane_events (
    id bigserial PRIMARY KEY, crane_id text NOT NULL REFERENCES cranes(id),
    kind text NOT NULL, message text NOT NULL, occurred_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS events_time_idx ON crane_events(occurred_at);
