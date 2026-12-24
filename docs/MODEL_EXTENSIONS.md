# Proposed catalog model extensions

Connectors log every filled field that has no place in the model. `python -m catalog_ingest gaps` shows them. The counts below are from the sample feeds, counting accepted items only.

| Gap | Seen in | Items | What is lost today |
|---|---|---|---|
| Modifiers | Urban Bites `modifiers` | 2 | Choices such as a dip or extra cheese, and their prices |
| Bundles | Urban Bites `combo_items`, FreshMart `free_with` | 2 | Which items a combo contains, and what comes free |
| Multi-pack units | Stockwell `case`, FreshMart `6 x 200 ml` | 3 | How many units are in a pack, and the case price |

## 1. Multi-pack units, first

Smallest change, and seen at two merchants. Today `6 x 200 ml` is stored as 1200 ml, so a pack of six small bottles looks like one large bottle.

```sql
ALTER TABLE variants ADD COLUMN pack_count integer NOT NULL DEFAULT 1 CHECK (pack_count > 0);
```

`size` then means one unit. A Stockwell case becomes its own variant with its own price.

## 2. Bundles

```sql
CREATE TABLE bundle_items (
    merchant_id text NOT NULL,
    bundle_sku text NOT NULL,
    sku text NOT NULL,
    quantity integer NOT NULL DEFAULT 1 CHECK (quantity > 0),
    PRIMARY KEY (merchant_id, bundle_sku, sku),
    FOREIGN KEY (merchant_id, bundle_sku) REFERENCES variants (merchant_id, sku) ON DELETE CASCADE
);
```

`sku` has no foreign key, because the contained item can be in quarantine.

## 3. Modifiers

```sql
CREATE TABLE modifier_groups (
    merchant_id text NOT NULL,
    item_id text NOT NULL,
    name text NOT NULL,
    min_choices integer NOT NULL DEFAULT 0,
    max_choices integer NOT NULL,
    options jsonb NOT NULL,  -- [{"name": "Garlic", "price": "20.00"}]
    PRIMARY KEY (merchant_id, item_id, name),
    FOREIGN KEY (merchant_id, item_id) REFERENCES items ON DELETE CASCADE
);
```

Options stay in JSON until something needs to search them.

## Not proposed

Spice level, hazard class, nutrition grade, serving size and packaging each come from one merchant. They are worth a column once a second merchant sends them.

## Making a change

Add the field to `models.py`, `content_hash` and `schema.sql`, fill it in the connectors, add it to `mapped`, and raise `MODEL_VERSION`. The next run then rewrites every item. `schema.sql` only creates missing tables, so existing databases also need the `ALTER TABLE`.
