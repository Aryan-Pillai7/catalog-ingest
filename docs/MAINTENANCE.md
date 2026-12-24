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

A whole connector can be this short:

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

Fields that are not in `mapped` show up in the `gaps` report.
