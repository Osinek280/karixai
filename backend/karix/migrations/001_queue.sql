-- Work done in the background. A task survives a restart of any service.
CREATE TABLE tasks(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind text NOT NULL,
    lane text NOT NULL,
    payload jsonb NOT NULL DEFAULT '{}',
    -- Two waiting tasks with the same key would do the same work twice.
    key text,
    priority int NOT NULL DEFAULT 0,
    state text NOT NULL DEFAULT 'queued'
        CHECK (state IN ('queued', 'running', 'done', 'failed')),
    run_at timestamptz NOT NULL DEFAULT now(),
    attempts int NOT NULL DEFAULT 0,
    error text,
    created timestamptz NOT NULL DEFAULT now(),
    finished timestamptz
);
CREATE UNIQUE INDEX tasks_one_waiting ON tasks(key) WHERE state = 'queued';
CREATE INDEX tasks_next ON tasks(lane, priority DESC, run_at, id) WHERE state = 'queued';

CREATE TABLE worker(
    id int PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    seen timestamptz NOT NULL
);
