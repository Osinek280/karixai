CREATE TABLE creators(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    platform text NOT NULL,
    external_id text NOT NULL,
    name text NOT NULL,
    handle text NOT NULL DEFAULT '',
    avatar text NOT NULL DEFAULT '',
    description text NOT NULL DEFAULT '',
    country text NOT NULL DEFAULT '',
    -- NULL when the creator hides it.
    subscribers bigint,
    latest timestamptz,
    -- The latest videos: id, title, description, published, language.
    videos jsonb NOT NULL DEFAULT '[]',
    -- The platform does not allow keeping its data for more than 30 days without a refresh.
    fetched timestamptz NOT NULL DEFAULT now(),
    -- The channel does not exist any more, or its data was cleared.
    gone boolean NOT NULL DEFAULT false,
    UNIQUE (platform, external_id)
);

CREATE TABLE contacts(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    creator_id bigint NOT NULL REFERENCES creators ON DELETE CASCADE,
    email text NOT NULL,
    business boolean NOT NULL,
    -- Only certain addresses get mail without asking the user.
    certain boolean NOT NULL,
    reason text NOT NULL DEFAULT '',
    source text NOT NULL,
    -- What the user decided about a doubtful address. Wins over `certain`.
    accepted boolean,
    UNIQUE (creator_id, email)
);

CREATE TABLE searches(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id bigint NOT NULL REFERENCES products,
    platform text NOT NULL DEFAULT 'youtube',
    name text NOT NULL,
    wanted int NOT NULL CHECK (wanted > 0),
    by_videos boolean NOT NULL,
    by_channels boolean NOT NULL,
    state text NOT NULL DEFAULT 'running' CHECK (state IN ('running', 'paused', 'done', 'stopped')),
    -- Why a running search is waiting.
    note text,
    created timestamptz NOT NULL DEFAULT now(),
    finished timestamptz,
    CHECK (by_videos OR by_channels)
);

CREATE TABLE search_queries(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    search_id bigint NOT NULL REFERENCES searches ON DELETE CASCADE,
    phrase text NOT NULL,
    source text NOT NULL CHECK (source IN ('video', 'channel')),
    pages int NOT NULL DEFAULT 0,
    next_page text,
    found int NOT NULL DEFAULT 0
);

CREATE TABLE candidates(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    search_id bigint NOT NULL REFERENCES searches ON DELETE CASCADE,
    external_id text NOT NULL,
    hits int NOT NULL DEFAULT 1,
    -- checked: counted as new. known: already evaluated for this product before.
    state text NOT NULL DEFAULT 'new' CHECK (state IN ('new', 'checked', 'known', 'gone')),
    UNIQUE (search_id, external_id)
);

CREATE TABLE evaluations(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id bigint NOT NULL REFERENCES products ON DELETE CASCADE,
    creator_id bigint NOT NULL REFERENCES creators ON DELETE CASCADE,
    -- The search that found the creator, NULL when taken from the base.
    search_id bigint REFERENCES searches ON DELETE SET NULL,
    verdict text NOT NULL DEFAULT 'waiting'
        CHECK (verdict IN ('waiting', 'match', 'no_match', 'review')),
    -- For every requirement: kind, label, required, status, reason, quote.
    results jsonb NOT NULL DEFAULT '[]',
    summary text NOT NULL DEFAULT '',
    -- The number of additional requirements that are met.
    score int NOT NULL DEFAULT 0,
    -- The user's own decision. Wins over the verdict.
    decision text CHECK (decision IN ('match', 'no_match')),
    version int NOT NULL DEFAULT 0,
    -- What the AI was asked, to not pay twice for the same question.
    asked text,
    answer jsonb,
    updated timestamptz NOT NULL DEFAULT now(),
    UNIQUE (product_id, creator_id)
);
CREATE INDEX evaluations_creator ON evaluations(creator_id);
CREATE INDEX evaluations_search ON evaluations(search_id);
