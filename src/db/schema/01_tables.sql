-- 01_tables.sql
-- Core tables for the supermarket basket database.
-- Design: third normal form (3NF). Each fact is stored once:
--   members      one row per customer
--   items        one row per distinct product name
--   baskets      one row per shopping trip (member + date)
--   basket_items one row per product in a basket, with its quantity

CREATE TABLE IF NOT EXISTS members (
    member_id     INTEGER PRIMARY KEY CHECK (member_id > 0)
) STRICT;

CREATE TABLE IF NOT EXISTS items (
    item_id       INTEGER PRIMARY KEY,
    item_name     TEXT    NOT NULL UNIQUE
                  CHECK (item_name <> '' AND item_name = lower(trim(item_name)))
) STRICT;

CREATE TABLE IF NOT EXISTS baskets (
    basket_id     INTEGER PRIMARY KEY,
    member_id     INTEGER NOT NULL
                  REFERENCES members (member_id) ON DELETE CASCADE,
    purchase_date TEXT    NOT NULL
                  CHECK (date(purchase_date) IS purchase_date),   -- real date, YYYY-MM-DD
    UNIQUE (member_id, purchase_date)                             -- one basket per member per day
) STRICT;

CREATE TABLE IF NOT EXISTS basket_items (
    basket_id     INTEGER NOT NULL
                  REFERENCES baskets (basket_id) ON DELETE CASCADE,
    item_id       INTEGER NOT NULL
                  REFERENCES items (item_id) ON DELETE RESTRICT,
    quantity      INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
    PRIMARY KEY (basket_id, item_id)                              -- an item appears once per basket
) STRICT;
