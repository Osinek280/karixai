-- The state of reading the user's mailbox.
CREATE TABLE mailbox(
    id int PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    email text NOT NULL,
    -- The start of the last reading that succeeded in every folder. Reminders depend on it.
    checked timestamptz,
    problem text,
    folders text[] NOT NULL DEFAULT '{}'
);

-- How far every folder has been read.
CREATE TABLE mail_folders(
    email text NOT NULL,
    folder text NOT NULL,
    uidvalidity bigint NOT NULL,
    uid bigint NOT NULL,
    PRIMARY KEY (email, folder)
);

-- Answers that fit no conversation, or more than one. The user assigns or ignores them.
CREATE TABLE strays(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    message_id text NOT NULL UNIQUE,
    from_email text NOT NULL,
    from_name text NOT NULL DEFAULT '',
    subject text NOT NULL DEFAULT '',
    body text NOT NULL,
    at timestamptz NOT NULL,
    state text NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'assigned', 'ignored'))
);

ALTER TABLE messages
    -- Why it is not certain that a received message belongs here. NULL when it is.
    ADD COLUMN doubt text,
    -- The words of the creator on which the recognition is based, and its short summary.
    ADD COLUMN quote text NOT NULL DEFAULT '',
    ADD COLUMN summary text NOT NULL DEFAULT '',
    -- What the user should check in a draft written by the AI.
    ADD COLUMN warning text NOT NULL DEFAULT '';

-- What the user should know about, e.g. that a creator agreed.
CREATE TABLE notices(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id bigint NOT NULL REFERENCES conversations,
    title text NOT NULL,
    body text NOT NULL,
    created timestamptz NOT NULL DEFAULT now(),
    seen timestamptz,
    -- The mail about it. sending: handed to the server, never repeated by itself.
    mail text NOT NULL DEFAULT 'waiting'
        CHECK (mail IN ('none', 'waiting', 'sending', 'sent', 'failed')),
    error text
);
