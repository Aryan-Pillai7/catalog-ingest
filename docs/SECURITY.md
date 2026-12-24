# Keys and private data

## API keys

A merchant whose feed needs a key names a variable. The key itself goes in `.env`, which Git ignores.

```toml
[merchants.newshop]
connector = "freshmart"
source = "https://feeds.newshop.example/catalog.csv"
api_key_env = "NEWSHOP_API_KEY"
every_minutes = 1440
```

```bash
copy .env.example .env      # cp on Linux and Mac. Then add NEWSHOP_API_KEY=...
```

The key is sent as `Authorization: Bearer ...`.

| Risk | What prevents it |
|---|---|
| A key in the settings or in an address | `merchants.toml` refuses it, without repeating it |
| A key in Git | `.env` is ignored, and every push checks the whole history |
| A key in logs, run records or alerts | Known secret values are replaced with `[hidden]` |
| A key read on the network | It is only sent over HTTPS, except to this computer |
| A key sent to someone else | A redirect to another address is refused, and `--source` never gets a key |

## Partner data

- Put real feeds in `private/` and quarantine reports in `reports/`. Git ignores both.
- Quarantine keeps bad records as the partner sent them. They are deleted after 30 days.
- The `feeds/` folder holds only the synthetic company and public Open Food Facts data.

## If a key leaks

1. Ask the partner for a new key and to cancel the old one. Do this first: deleting it from Git is not enough.
2. Put the new key in `.env` and run the merchant again.
3. Open a [maintenance request](MAINTENANCE.md), without the key in it.
