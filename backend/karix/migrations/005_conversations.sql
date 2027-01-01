-- One conversation is one creator and one product.
CREATE TABLE conversations(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id bigint NOT NULL REFERENCES products,
    creator_id bigint NOT NULL REFERENCES creators,
    -- Copies, because the profile of a creator changes and the history must not.
    channel text NOT NULL,
    address text NOT NULL CHECK (address = lower(address)),
    -- queued: the first mail has not left yet. waiting: the creator's turn.
    -- decision: the user's turn, a draft may be ready. accepted and manual: the
    -- user took over and nothing is automatic. ended: see `outcome`.
    state text NOT NULL DEFAULT 'queued'
        CHECK (state IN ('queued', 'waiting', 'decision', 'accepted', 'manual', 'ended')),
    outcome text CHECK (outcome IN
        ('no_reply', 'offers_used', 'opted_out', 'bounced', 'by_user', 'product_removed')),
    created timestamptz NOT NULL DEFAULT now(),
    changed timestamptz NOT NULL DEFAULT now(),
    CHECK ((state = 'ended') = (outcome IS NOT NULL)),
    UNIQUE (product_id, creator_id),
    -- Several channels may share an address. It gets one mail about a product.
    UNIQUE (product_id, address)
);
-- Nobody gets mail about another product in the middle of a conversation.
CREATE UNIQUE INDEX conversations_one_open ON conversations(address) WHERE state <> 'ended';
CREATE INDEX conversations_creator ON conversations(creator_id);

CREATE TABLE messages(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id bigint NOT NULL REFERENCES conversations ON DELETE CASCADE,
    -- first, follow_up, offer (the next one) and reply are sent, received is not.
    kind text NOT NULL CHECK (kind IN ('first', 'follow_up', 'offer', 'reply', 'received')),
    -- draft: waits for the approval of the user. queued: leaves by itself.
    -- sending: handed to the mail server at this moment. uncertain: sending was cut
    -- off and it is not known if the mail left, so only the user may repeat it.
    state text NOT NULL CHECK (state IN
        ('draft', 'queued', 'sending', 'sent', 'uncertain', 'failed', 'cancelled', 'received')),
    -- What the message is an answer to, e.g. 'first' or 'follow_up:12'.
    slot text,
    offer_id bigint REFERENCES offers ON DELETE SET NULL,
    offer_name text NOT NULL DEFAULT '',
    -- The offer as it was sent, with its variables filled in and without the footer.
    offer_text text NOT NULL DEFAULT '',
    sender text NOT NULL DEFAULT '',
    recipient text NOT NULL DEFAULT '',
    subject text NOT NULL DEFAULT '',
    -- The whole text, with the footer once it was sent. Empty for a waiting first
    -- mail, which is made from the current offer at the moment of sending.
    body text NOT NULL DEFAULT '',
    -- The Message-ID header with its angle brackets.
    header_id text UNIQUE,
    in_reply_to text,
    not_before timestamptz NOT NULL DEFAULT now(),
    problem text,
    created timestamptz NOT NULL DEFAULT now(),
    -- When it was sent or received.
    at timestamptz,
    CHECK ((kind = 'received') = (state = 'received')),
    CHECK (kind = 'received' OR slot IS NOT NULL),
    CHECK (state NOT IN ('sending', 'sent', 'uncertain') OR
        (header_id IS NOT NULL AND recipient <> '' AND body <> ''))
);
-- The same message cannot be sent twice, whatever the program does.
CREATE UNIQUE INDEX messages_once ON messages(conversation_id, slot) WHERE state <> 'cancelled';
CREATE INDEX messages_conversation ON messages(conversation_id, id);
CREATE INDEX messages_waiting ON messages(not_before)
    WHERE state IN ('queued', 'sending', 'uncertain', 'draft');
CREATE INDEX messages_sent ON messages(at) WHERE state = 'sent';

-- No product ever writes to these.
CREATE TABLE blocked_addresses(
    address text PRIMARY KEY CHECK (address = lower(address)),
    reason text NOT NULL CHECK (reason IN ('opted_out', 'bounced', 'by_user')),
    created timestamptz NOT NULL DEFAULT now()
);

-- test: nothing leaves. trial: only to `trial_addresses`. live: to everybody.
ALTER TABLE settings
    ADD send_mode text NOT NULL DEFAULT 'test' CHECK (send_mode IN ('test', 'trial', 'live')),
    ADD trial_addresses text[] NOT NULL DEFAULT '{}',
    ADD daily_limit int NOT NULL DEFAULT 30 CHECK (daily_limit BETWEEN 1 AND 400),
    -- Why sending stopped by itself. Only the user starts it again.
    ADD send_paused text,
    ADD send_failures int NOT NULL DEFAULT 0,
    -- The last complete reading of the inbox. Follow-ups wait for a fresh one.
    ADD inbox_read timestamptz;
