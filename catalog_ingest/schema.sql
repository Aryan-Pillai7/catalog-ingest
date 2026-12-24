-- Catalog tables: the catalog itself, then runs, quarantine and model gaps. Safe to run on every start.

CREATE TABLE IF NOT EXISTS merchants (
    merchant_id text PRIMARY KEY,
    registered_at timestamptz NOT NULL DEFAULT now(),
    last_update_at timestamptz,  -- when the newest feed that loaded was delivered
    last_tried_at timestamptz,   -- delivery time of the newest feed that was read, good or broken
    late_alert_at timestamptz    -- set while the merchant is late and the team has been told
);

CREATE TABLE IF NOT EXISTS items (
    merchant_id text NOT NULL REFERENCES merchants,
    item_id text NOT NULL,
    name text NOT NULL,
    brand text,
    category text,
    content_hash char(64) NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (merchant_id, item_id)
);

CREATE TABLE IF NOT EXISTS variants (
    merchant_id text NOT NULL,
    sku text NOT NULL,
    item_id text NOT NULL,
    title text,
    gtin text,
    size_value numeric(12, 3),
    size_unit text CHECK (size_unit IN ('g', 'ml', 'piece')),
    price numeric(12, 2) CHECK (price > 0),
    currency char(3),
    availability text NOT NULL CHECK (availability IN ('in_stock', 'out_of_stock', 'unknown')),
    quantity integer,
    PRIMARY KEY (merchant_id, sku),
    FOREIGN KEY (merchant_id, item_id) REFERENCES items
);
CREATE INDEX IF NOT EXISTS variants_by_item ON variants (merchant_id, item_id);
CREATE INDEX IF NOT EXISTS variants_by_gtin ON variants (gtin) WHERE gtin IS NOT NULL;

CREATE TABLE IF NOT EXISTS runs (
    run_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    merchant_id text NOT NULL REFERENCES merchants,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    status text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'ok', 'failed')),
    error text,
    records integer NOT NULL DEFAULT 0,
    added integer NOT NULL DEFAULT 0,
    updated integer NOT NULL DEFAULT 0,
    unchanged integer NOT NULL DEFAULT 0,
    quarantined integer NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS runs_by_merchant ON runs (merchant_id, run_id DESC);

CREATE TABLE IF NOT EXISTS quarantine (
    run_id bigint NOT NULL REFERENCES runs ON DELETE CASCADE,
    position text NOT NULL,
    problems jsonb NOT NULL,
    raw jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS quarantine_by_run ON quarantine (run_id);

CREATE TABLE IF NOT EXISTS model_gaps (
    merchant_id text NOT NULL REFERENCES merchants,
    field text NOT NULL,
    kind text NOT NULL,
    records integer NOT NULL,
    example jsonb NOT NULL,
    PRIMARY KEY (merchant_id, field, kind)
);
