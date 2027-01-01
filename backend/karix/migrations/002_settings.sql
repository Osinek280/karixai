CREATE TABLE settings(
    id int PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    footer text NOT NULL DEFAULT '',
    notify_email text NOT NULL DEFAULT '',
    -- Dollars a month for OpenAI. NULL means no limit.
    ai_limit numeric CHECK (ai_limit >= 0) DEFAULT 20
);

-- Values are encrypted. The key is kept outside of the database.
CREATE TABLE secrets(
    name text PRIMARY KEY CHECK (name IN ('mail', 'openai', 'youtube')),
    value bytea NOT NULL,
    -- The last characters, enough to tell two keys apart.
    hint text NOT NULL DEFAULT '',
    -- Why a saved key does not work at the moment.
    problem text,
    checked timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE mail_account(
    id int PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    kind text NOT NULL CHECK (kind IN ('gmail', 'custom')),
    sender text NOT NULL,
    email text NOT NULL,
    login text NOT NULL,
    smtp_host text NOT NULL,
    smtp_port int NOT NULL,
    smtp_security text NOT NULL CHECK (smtp_security IN ('ssl', 'starttls')),
    imap_host text NOT NULL,
    imap_port int NOT NULL,
    imap_security text NOT NULL CHECK (imap_security IN ('ssl', 'starttls')),
    problem text,
    checked timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ai_usage(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at timestamptz NOT NULL DEFAULT now(),
    purpose text NOT NULL,
    model text NOT NULL,
    input_tokens int NOT NULL,
    cached_tokens int NOT NULL,
    output_tokens int NOT NULL,
    cost numeric NOT NULL
);
CREATE INDEX ai_usage_at ON ai_usage(at);
INSERT INTO settings DEFAULT VALUES;
