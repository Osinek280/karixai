-- The data was cleared because it was too old. Unlike `gone`, it can be fetched again.
ALTER TABLE creators ADD COLUMN expired boolean NOT NULL DEFAULT false;
