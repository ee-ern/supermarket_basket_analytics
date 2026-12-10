-- Extra indexes. Search by member and items-in-basket already use the PK/UNIQUE indexes.

-- date searches and monthly trends
CREATE INDEX IF NOT EXISTS idx_baskets_purchase_date
    ON baskets (purchase_date);

-- baskets containing an item
CREATE INDEX IF NOT EXISTS idx_basket_items_item_id
    ON basket_items (item_id);
