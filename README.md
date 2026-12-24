# catalog-ingest

**Product catalogs from many merchants, in any format, in one clean PostgreSQL catalog.**

[![CI](https://github.com/Aryan-Pillai7/catalog-ingest/actions/workflows/ci.yml/badge.svg)](https://github.com/Aryan-Pillai7/catalog-ingest/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11+-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Pydantic](https://img.shields.io/badge/validated%20by-Pydantic-E92063?logo=pydantic&logoColor=white)

It reads CSV, JSON, XML and the Open Food Facts API. Bad records go to quarantine with the reason, instead of failing the feed. Only items that changed are written, and you get an alert when a merchant is late.

## Quick start

Needs Python 3.11 or later and a running PostgreSQL. It creates its own `catalog` schema and touches nothing else.

```bash
git clone https://github.com/Aryan-Pillai7/catalog-ingest
cd catalog-ingest
pip install "pydantic>=2.10" "psycopg2-binary>=2.9.10"
python -m catalog_ingest run
```

It asks for the PostgreSQL password, or reads `PGPASSWORD` or `DATABASE_URL` from the environment or a private `.env` file.

```text
freshmart      ok          10 read      7 added      0 updated      0 unchanged     3 quarantined
urbanbites     ok           6 read      4 added      0 updated      0 unchanged     2 quarantined
stockwell      ok           5 read      3 added      0 updated      0 unchanged     2 quarantined
openfoodfacts  ok          15 read     13 added      0 updated      0 unchanged     2 quarantined
```

Why were they quarantined?

```text
$ python -m catalog_ingest quarantine freshmart
freshmart      line 9                 missing_price     variants.0.price: FM-1006-250 has no price
freshmart      line 10                invalid_unit      variants.0.size: unknown unit 'bunch'
freshmart      line 11                duplicate_sku     variants.0.sku: FM-1001-1K is already used by line 2
```

| Command | Does |
|---|---|
| `run [NAME] [--source FILE]` | Ingests all merchants, or one |
| `watch` | Ingests new feeds and alerts about late ones, every 5 minutes |
| `check` | Checks for late merchants once, for use with a scheduler |
| `status` | Last run and last update of each merchant |
| `quarantine [NAME] [--csv FILE]` | Bad records and why, also as a file for the partner |
| `gaps` | Partner fields that do not fit the catalog model |

## How it works

```mermaid
flowchart LR
    subgraph nilgrove["Nilgrove Retail Group, synthetic"]
        csv["FreshMart<br>CSV"]
        json["Urban Bites<br>JSON"]
        xml["Stockwell<br>XML"]
    end
    csv --> connectors
    json --> connectors
    xml --> connectors
    api["Open Food Facts<br>API"] --> connectors
    connectors["<b>Connectors</b><br>one class per format"] --> checks["<b>Checks</b><br>Pydantic and<br>quality rules"]
    checks -- good --> hash["<b>Hash</b><br>skip unchanged"] --> pg[("PostgreSQL<br>catalog")]
    checks -- bad --> quarantine[("Quarantine<br>with reasons")]
    connectors -- "fields that do not fit" --> gaps[("Model gaps")]
    watch["<b>Watcher</b><br>every 5 minutes"] --> connectors
    watch -- "late / recovered" --> alert["Webhook or file"]
```

- **All or nothing per feed.** A feed that is cut off, empty or mostly bad changes nothing, and yesterday's catalog stays live.
- **Quarantine is per item.** If one variant is bad, the whole item waits and its last good version stays.
- **Re-reading an old file does not count as an update.** Freshness follows when the file was delivered. For an address, it is when the download worked.
- **One alert when late, one when back.** With a 5 minute grace period and a check every 5 minutes, it comes about 10 minutes after the missed window, as long as `watch` is running. A failed alert is sent again.

## Adding a format

Add one file to `catalog_ingest/connectors/`. It is found automatically, and fields missing from `mapped` show up in `gaps`.

```python
class CornerShop(Connector):
    name = "cornershop"
    mapped = frozenset({"id", "name", "price"})

    def records(self):
        with open(self.source) as file:
            for number, line in enumerate(file, 1):
                yield f"line {number}", json.loads(line)

    def to_item(self, raw):
        variant = {"sku": raw.get("id"), "price": self.price(raw.get("price"))}
        return {"item_id": raw.get("id"), "name": raw.get("name"), "variants": [variant]}
```

Then point a merchant at it in [`merchants.toml`](merchants.toml).

## Keys and private data

A feed can be a file or an HTTPS address with an API key. Keys live in `.env`, which Git ignores. They are refused in the settings, hidden in logs and stored errors, and never sent over plain HTTP or to another address. CI checks the whole Git history for secrets. Details are in [Keys and private data](docs/SECURITY.md).

## Speed

`python scripts/benchmark.py` runs 50,000 generated items, 12,500 per format with 1 in 100 bad.

| Run | Seconds | Written |
|---|---|---|
| First load | 8.3 | 49,500 |
| Nothing changed | 3.0 | 0 |
| 1% changed | 3.5 | 500 |

Measured on Linux with 2 CPU cores, Python 3.13 and PostgreSQL 16 on the same machine.

## Tests

```bash
pip install pytest
python -m pytest
```

Eight system tests run the feeds through the whole pipeline into your PostgreSQL, each in a temporary schema. They cover broken feeds, changed items, late merchants, API paging and key handling. API tests use a local server.

## Limits

- An item that disappears from a feed stays in the catalog.
- Open Food Facts has no prices or stock, so those items have none.
- The sample company, [Nilgrove Retail Group](feeds/nilgrove/README.md), is synthetic. FreshMart, Urban Bites and Stockwell are its three businesses. The Open Food Facts sample is real data from its API.

## Docs

[Runbook](docs/RUNBOOK.md) · [Model extensions](docs/MODEL_EXTENSIONS.md) · [Maintenance](docs/MAINTENANCE.md) · [Security](docs/SECURITY.md) · [Plan](docs/PLAN.md)

Sample data in `feeds/openfoodfacts.json` is from [Open Food Facts](https://world.openfoodfacts.org), under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/).
