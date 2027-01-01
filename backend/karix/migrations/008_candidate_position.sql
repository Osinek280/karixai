-- The best place of a channel among the results of any phrase.
ALTER TABLE candidates ADD COLUMN position int NOT NULL DEFAULT 0;
