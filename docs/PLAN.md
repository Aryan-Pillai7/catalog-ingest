# Plan

One service that reads product catalogs from merchants who each send a different format, and keeps one clean catalog in PostgreSQL.

## Flow

1. A **connector** reads a merchant's feed and translates each record to the shared shape.
2. **Pydantic and quality checks** accept the record or quarantine it with the reasons.
3. Accepted items are **hashed**. Only new and changed ones are written, in batches.
4. Fields that have no place in the model are **logged as gaps**, as evidence for extending it.
5. A **watcher** picks up new feeds and alerts when a merchant is late.

## Decisions

| Question | Choice | Why |
|---|---|---|
| What is quarantined? | The whole item, even if one variant is bad | The last good version stays live, instead of a variant silently disappearing |
| What if the whole feed is broken? | One transaction per feed, rolled back | Half a catalog is worse than yesterday's catalog |
| When does a merchant count as updated? | When it delivered a feed that loaded | Reading an old file again must not make it look fresh |
| How are formats added? | One class in `connectors/`, found automatically | No other file needs to change |
| Where does it run? | Python and a local PostgreSQL | No cloud account. Alerts go to a file unless a webhook is set |

## Steps

1. Plan, repo and README
2. Catalog model, four connectors, checks and PostgreSQL
3. Freshness alerts, model gaps, runbook, system tests and a 50,000 item run
