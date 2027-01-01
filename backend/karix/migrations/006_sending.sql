ALTER TABLE settings
    -- Refusals in a row. Too many of them pause the sending.
    ADD COLUMN failures int NOT NULL DEFAULT 0,
    -- The server could not be reached, so it is left alone until then.
    ADD COLUMN hold_until timestamptz;
ALTER TABLE messages
    -- How many times the server asked to try again later.
    ADD COLUMN tries int NOT NULL DEFAULT 0,
    -- The footer that `body` ends with, to take the text without it.
    ADD COLUMN footer text NOT NULL DEFAULT '';
