CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE IF NOT EXISTS telemetry (
    time TIMESTAMPTZ NOT NULL,
    asset_id TEXT NOT NULL,
    frequency_hz DOUBLE PRECISION NOT NULL,
    current_a DOUBLE PRECISION NOT NULL,
    bus_voltage_v DOUBLE PRECISION NOT NULL,
    temperature_c DOUBLE PRECISION NOT NULL,
    rpm DOUBLE PRECISION NOT NULL
);

SELECT create_hypertable('telemetry', 'time', if_not_exists => TRUE);

CREATE INDEX IF NOT EXISTS telemetry_asset_time_idx
    ON telemetry (asset_id, time DESC);
