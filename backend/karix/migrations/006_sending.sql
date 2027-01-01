-- Refusals in a row. Too many of them stop the sending.
ALTER TABLE settings ADD COLUMN failures int NOT NULL DEFAULT 0;
-- How many times the server asked to try this message again later.
ALTER TABLE messages ADD COLUMN tries int NOT NULL DEFAULT 0;
