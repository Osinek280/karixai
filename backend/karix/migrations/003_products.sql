CREATE TABLE products(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL,
    platform text NOT NULL DEFAULT '',
    description text NOT NULL DEFAULT '',
    url text NOT NULL DEFAULT '',
    trailer text NOT NULL DEFAULT '',
    subject text NOT NULL DEFAULT '',
    -- Grows with every change that makes the earlier evaluations outdated.
    version int NOT NULL DEFAULT 1,
    created timestamptz NOT NULL DEFAULT now(),
    -- A removed product stays, because the history of messages refers to it.
    removed timestamptz
);

CREATE TABLE criteria(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id bigint NOT NULL REFERENCES products ON DELETE CASCADE,
    position int NOT NULL,
    kind text NOT NULL
        CHECK (kind IN ('topic', 'content', 'language', 'activity', 'subscribers', 'other')),
    required boolean NOT NULL,
    text text NOT NULL DEFAULT '',
    languages text[] NOT NULL DEFAULT '{}',
    days int,
    minimum bigint,
    maximum bigint
);
CREATE INDEX criteria_product ON criteria(product_id, position);

CREATE TABLE offers(
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id bigint NOT NULL REFERENCES products ON DELETE CASCADE,
    position int NOT NULL,
    name text NOT NULL,
    body text NOT NULL
);
CREATE INDEX offers_product ON offers(product_id, position);
