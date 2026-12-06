-- 02_indexes.sql
-- Extra indexes for the searches the app runs most.
-- (Primary keys and UNIQUE constraints already create their own indexes:
--  baskets(member_id, purchase_date) covers "search by member",
--  basket_items(basket_id, item_id) covers "items in a basket".)

-- Search by date or date range, monthly trends.
CREATE INDEX IF NOT EXISTS idx_baskets_purchase_date
    ON baskets (purchase_date);

-- "Which baskets contain item X?" (item search, co-occurrence, top items).
CREATE INDEX IF NOT EXISTS idx_basket_items_item_id
    ON basket_items (item_id);
