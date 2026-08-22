-- Apply this migration to databases initialized before incidents and multi-consumer idempotency were introduced.
ALTER TABLE processed_events DROP CONSTRAINT IF EXISTS processed_events_pkey;
ALTER TABLE processed_events ADD PRIMARY KEY (event_id, consumer_name);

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
