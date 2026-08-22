CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS organizations (
    organization_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO organizations (organization_id, name)
VALUES ('00000000-0000-0000-0000-000000000001', 'CORTEX Local Operations')
ON CONFLICT (organization_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS users (
    user_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(organization_id),
    username TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('ADMIN', 'OPERATOR', 'ANALYST', 'INVESTIGATOR', 'AUDITOR', 'VIEWER')),
    password_salt TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, username)
);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    token_id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(user_id),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS event_log (
    event_id UUID PRIMARY KEY,
    event_type TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    source TEXT NOT NULL,
    event_time TIMESTAMPTZ NOT NULL,
    ingestion_time TIMESTAMPTZ NOT NULL,
    correlation_id UUID NOT NULL,
    trace_id UUID NOT NULL,
    payload JSONB NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS event_log_event_time_idx ON event_log (event_time DESC);
CREATE INDEX IF NOT EXISTS event_log_type_idx ON event_log (event_type);

CREATE TABLE IF NOT EXISTS processed_events (
    event_id UUID NOT NULL,
    consumer_name TEXT NOT NULL,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (event_id, consumer_name)
);

CREATE TABLE IF NOT EXISTS sensors (
    sensor_id TEXT PRIMARY KEY,
    sensor_type TEXT NOT NULL,
    name TEXT NOT NULL,
    position GEOMETRY(Point, 4326) NOT NULL,
    status TEXT NOT NULL DEFAULT 'ONLINE',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO sensors (sensor_id, sensor_type, name, position)
VALUES
    ('CAM-001', 'CAMERA', 'Avenida Rio Branco', ST_SetSRID(ST_MakePoint(-43.1758, -22.9072), 4326)),
    ('CAM-002', 'CAMERA', 'Praça Mauá', ST_SetSRID(ST_MakePoint(-43.1805, -22.8953), 4326)),
    ('CAM-003', 'CAMERA', 'Lapa', ST_SetSRID(ST_MakePoint(-43.1819, -22.9139), 4326))
ON CONFLICT (sensor_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS tracks (
    track_id TEXT PRIMARY KEY,
    object_type TEXT NOT NULL,
    first_seen TIMESTAMPTZ NOT NULL,
    last_seen TIMESTAMPTZ NOT NULL,
    position GEOMETRY(Point, 4326) NOT NULL,
    velocity_mps DOUBLE PRECISION NOT NULL DEFAULT 0,
    direction_degrees DOUBLE PRECISION NOT NULL DEFAULT 0,
    observations INTEGER NOT NULL DEFAULT 1,
    source_sensors TEXT[] NOT NULL DEFAULT '{}',
    confidence DOUBLE PRECISION NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS tracks_position_idx ON tracks USING GIST (position);
CREATE INDEX IF NOT EXISTS tracks_last_seen_idx ON tracks (last_seen DESC);

CREATE TABLE IF NOT EXISTS track_observations (
    observation_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_id UUID NOT NULL UNIQUE REFERENCES event_log(event_id),
    track_id TEXT NOT NULL REFERENCES tracks(track_id),
    camera_id TEXT NOT NULL REFERENCES sensors(sensor_id),
    observed_at TIMESTAMPTZ NOT NULL,
    position GEOMETRY(Point, 4326) NOT NULL,
    confidence DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS incidents (
    incident_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    status TEXT NOT NULL CHECK (status IN ('OPEN', 'ACKNOWLEDGED', 'CLOSED')),
    severity TEXT NOT NULL CHECK (severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    tracks TEXT[] NOT NULL,
    event_count INTEGER NOT NULL DEFAULT 1,
    confidence DOUBLE PRECISION NOT NULL,
    reason JSONB NOT NULL
);

CREATE INDEX IF NOT EXISTS incidents_status_updated_idx ON incidents (status, updated_at DESC);

CREATE TABLE IF NOT EXISTS incident_events (
    incident_id UUID NOT NULL REFERENCES incidents(incident_id),
    event_id UUID NOT NULL REFERENCES event_log(event_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (incident_id, event_id)
);
