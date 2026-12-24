# Maintenance requests

Every change to a live merchant is a GitHub issue, so there is a record of who asked for what and why.

1. **Open** an issue with the *Maintenance request* form.
2. **Reproduce** it with a small sample of the partner's feed. Remove anything private.
3. **Change** the code on a branch. Add the sample to the tests if it shows a new case.
4. **Check** with `python -m pytest`, then run the real feed and compare `status` before and after.
5. **Close** the issue from the commit with `Fixes #12`, and note the change for the partner if there is one.

| Priority | When | Start within |
|---|---|---|
| High | A merchant's feed does not load | The same day |
| Normal | Some records are in quarantine, or a new merchant | 3 working days |
| Low | A model extension, or tidying up | Next planned work |

## Adding a merchant

- Known format: add it to `merchants.toml`.
- New format: add one file to `catalog_ingest/connectors/` with one `Connector` class, then add it to `merchants.toml`.
