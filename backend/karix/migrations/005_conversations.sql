-- Shared by sending (stage 5) and replies (stage 6).

ALTER TABLE settings
    -- test: nothing leaves this computer. trial: real mail, only to `trial_emails`. live: everyone.
    ADD COLUMN mode text NOT NULL DEFAULT 'test' CHECK (mode IN ('test', 'trial', 'live')),
    ADD COLUMN trial_emails text[] NOT NULL DEFAULT '{}',
    ADD COLUMN paused boolean NOT NULL DEFAULT false,
    ADD COLUMN pause_reason text,
    ADD COLUMN daily_limit int NOT NULL DEFAULT 30 CHECK (daily_limit BETWEEN 1 AND 500);

-- Addresses that never get mail again, whatever the product.
CREATE TABLE blocked(
    email text PRIMARY KEY,
    reason text NOT NULL CHECK (reason IN ('opt_out', 'bounced', 'manual')),
    created timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE conversations(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id bigint NOT NULL REFERENCES products,
    creator_id bigint NOT NULL REFERENCES creators,
    email text NOT NULL,
    -- The mode in which it was started. A test never counts as a contact with the creator.
    mode text NOT NULL CHECK (mode IN ('test', 'trial', 'live')),
    subject text NOT NULL,
    -- active: the program leads. decision: the user must act. closed: nothing more is sent.
    state text NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'decision', 'closed')),
    -- Why it waits for the user, in Polish.
    need text,
    outcome text CHECK (outcome IN ('accepted', 'no_reply', 'offers_exhausted', 'opted_out',
        'bounced', 'taken_over', 'ended', 'withdrawn')),
    created timestamptz NOT NULL DEFAULT now(),
    changed timestamptz NOT NULL DEFAULT now(),
    closed timestamptz,
    CHECK ((state = 'closed') = (outcome IS NOT NULL))
);
-- One open conversation for an address at a time, in every mode separately.
CREATE UNIQUE INDEX conversations_open ON conversations(email, mode) WHERE state <> 'closed';
CREATE INDEX conversations_creator ON conversations(creator_id, product_id);

CREATE TABLE messages(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id bigint NOT NULL REFERENCES conversations,
    direction text NOT NULL CHECK (direction IN ('out', 'in')),
    -- out: offer, reminder, answer, manual (written by the user in their own mail program).
    -- in: reply, auto (out of office), bounce.
    kind text NOT NULL CHECK (kind IN ('offer', 'reminder', 'answer', 'manual',
        'reply', 'auto', 'bounce')),
    -- draft: waits for approval. queued: will be sent at `due`. sending: handed to the server.
    -- uncertain: the connection broke and nobody knows whether it was sent.
    state text NOT NULL CHECK (state IN ('draft', 'queued', 'sending', 'sent', 'uncertain',
        'failed', 'cancelled', 'received')),
    -- What this message is within its conversation, e.g. "offer:7" or "reminder:7". The
    -- database refuses a second live one, so a mail cannot be sent twice.
    step text,
    offer_id bigint REFERENCES offers ON DELETE SET NULL,
    subject text NOT NULL DEFAULT '',
    -- The whole text with the footer, exactly as sent or received.
    body text NOT NULL,
    message_id text UNIQUE,
    in_reply_to text NOT NULL DEFAULT '',
    from_email text NOT NULL DEFAULT '',
    due timestamptz,
    -- When it was sent or received.
    at timestamptz,
    error text,
    -- in: accept, decline, question, own_price, opt_out, unclear. NULL while not recognized.
    intent text CHECK (intent IN ('accept', 'decline', 'question', 'own_price', 'opt_out',
        'unclear')),
    created timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX messages_conversation ON messages(conversation_id, id);
CREATE INDEX messages_waiting ON messages(due) WHERE state = 'queued';
CREATE UNIQUE INDEX messages_step ON messages(conversation_id, step)
    WHERE step IS NOT NULL AND state NOT IN ('cancelled', 'failed');
