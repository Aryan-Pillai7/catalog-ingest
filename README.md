<div align="center">

# catalog-ingest

**Every shop sends its product list in a different format. This turns them all into one clean catalog.**

[![CI](https://github.com/Aryan-Pillai7/catalog-ingest/actions/workflows/ci.yml/badge.svg)](https://github.com/Aryan-Pillai7/catalog-ingest/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-E92063?logo=pydantic&logoColor=white)

</div>

## What it does

| | |
|---|---|
| 🔌 **Reads any format** | CSV, JSON, XML and a live API. A new format needs one new class |
| 🧹 **Catches bad data** | Missing prices, wrong units and duplicates are set aside, with the reason |
| ⚡ **Writes only changes** | 50,000 items in about 9 seconds, and about 3 when little has changed |
| ⏰ **Notices late feeds** | Sends one alert when a shop is late, and one when it is back |
| 🔒 **Keeps keys private** | API keys never appear in the code, the logs or the alerts |

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.png">
  <img alt="Four merchant feeds go through connectors, quality checks and a change check into a clean PostgreSQL catalog. Bad records go to quarantine, fields that do not fit are logged, and a watcher sends an alert when a feed is late." src="docs/images/architecture-light.png">
</picture>

1. **Read.** Each shop has a small connector that understands its format.
2. **Check.** Good products move on. Bad ones wait in quarantine, and the last good version stays live.
3. **Save.** Only products that changed are written. If a whole feed is broken, nothing changes.
4. **Watch.** Every 5 minutes it picks up new feeds and looks for late ones.

## See it work

**Four formats go in**

<img alt="One run reads four feeds and shows how many products were added and quarantined" src="docs/images/run.png" width="720">

**One clean catalog comes out**

<img alt="Products from all four sources in one table, with the same units and price format" src="docs/images/catalog.png" width="620">

**Bad records come with a reason**

<img alt="Nine bad records, each with its place in the feed and what is wrong" src="docs/images/quarantine.png" width="860">

**Late shops get noticed**

<img alt="An alert that FreshMart is late, with when its feed was due" src="docs/images/alert.png" width="640">

## Try it

You need Python 3.11 or later and PostgreSQL.

```bash
pip install pydantic psycopg2-binary
python -m catalog_ingest run
```

## Read more

| | |
|---|---|
| [Runbook](docs/RUNBOOK.md) | What to do when a feed fails |
| [Model extensions](docs/MODEL_EXTENSIONS.md) | What partners send that the catalog cannot hold yet |
| [Maintenance](docs/MAINTENANCE.md) | How changes are requested, and how to add a shop |
| [Security](docs/SECURITY.md) | How keys and partner data stay private |
| [Plan](docs/PLAN.md) | The design and its reasons |

<sub>Sample data: [Nilgrove Retail Group](feeds/nilgrove/README.md) is a synthetic company that owns FreshMart, Urban Bites and Stockwell. The rest is real data from [Open Food Facts](https://world.openfoodfacts.org), under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/).</sub>
