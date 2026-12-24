# On-call runbook

An alert reads: `freshmart is late: a feed was due by 24 Dec 06:00 UTC, last update 23 Dec 06:00 UTC. Last error: ...`

The catalog keeps the last good version during every failure below, so nothing disappears while you look.

## First two minutes

```bash
python -m catalog_ingest status              # which merchants, and the last error
python -m catalog_ingest quarantine NAME     # which records are bad, and why
```

- **One merchant late:** find its error below.
- **All merchants late:** the watcher or PostgreSQL is down. Go to the last two rows.

## Failures

| Error or symptom | Cause | Fix |
|---|---|---|
| `feed not found` | The partner did not deliver, or the path changed | Check `source` in `merchants.toml`, then ask the partner to send it again |
| Late, with no error | The same old file is still there | Ask the partner for a new export |
| `not a readable XML / JSON / CSV file` | The upload was cut off, or has the wrong encoding | Ask for the file again. Do not repair it by hand |
| `missing columns: price` | The partner renamed or removed a column | Confirm with the partner, then change the connector |
| `120 of 200 records are bad` | The format changed | Run `quarantine`. One repeated problem means a connector change |
| `the feed is empty` | The partner's export failed | Ask for the file again |
| `no API key: set ..._API_KEY` | The key is missing from `.env` | Add it, then run the merchant again |
| `the server refused access (HTTP 401)` | The key is wrong or has expired | Ask the partner for a new key |
| `download failed: HTTP Error 429` | Too many requests to the partner | Nothing to do, the next check tries again. If it lasts, raise `every_minutes` |
| `download failed: HTTP Error 503` or a timeout | The partner's server is down | Nothing to do, the next check tries again |
| `another run for this merchant is in progress` | Two runs at once | Wait for the first one |
| `interrupted` | The process was stopped during a run | Run the merchant again |
| Alerts are not arriving | The webhook is down | Look for `was not sent` in the log. It is sent again at the next check |
| `PostgreSQL is not reachable` | The server is down, or the password is wrong | Start the service (`services.msc` on Windows), then check `PGPASSWORD`. The watcher reconnects by itself |
| No log lines for over 5 minutes while feeds are arriving | The watcher stopped | Start `python -m catalog_ingest watch` again |

## Common actions

```bash
python -m catalog_ingest run NAME                        # read a feed again
python -m catalog_ingest run NAME --source fixed.csv     # read a replacement file
python -m catalog_ingest quarantine NAME --csv reports/bad.csv   # report to send to the partner
```

A few bad records in a good feed are not an incident. Send the partner the report and open a maintenance request.

## Afterwards

You get a "recovered" alert when the merchant is fresh again. If the fix changed code or settings, open a [maintenance request](MAINTENANCE.md) so that it is on record.
