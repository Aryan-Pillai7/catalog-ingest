# System tests: real sample feeds go through the real pipeline into a real PostgreSQL.

import json
import os
import secrets
import shutil
import threading
from datetime import timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from catalog_ingest import cli, config, download, pipeline, watcher
from catalog_ingest.connectors import CONNECTORS, Connector, openfoodfacts

FEEDS = Path(__file__).parent.parent / "feeds"


def merchant(connector, source, **options):
    return config.Merchant(
        **{"id": connector, "connector": connector, "every_minutes": 60, "source": str(source)} | options
    )


def counts(result):
    c = result.counts
    return result.status, c["added"], c["updated"], c["unchanged"], c["quarantined"]


def test_four_formats_become_one_catalog(db, query):
    merchants = config.load("merchants.toml")
    first = {name: counts(pipeline.run(db, m)) for name, m in merchants.items()}
    assert first == {
        "freshmart": ("ok", 7, 0, 0, 3),
        "urbanbites": ("ok", 4, 0, 0, 2),
        "stockwell": ("ok", 3, 0, 0, 2),
        "openfoodfacts": ("ok", 13, 0, 0, 2),
    }
    rows = query("SELECT sku, size_value, size_unit, price, currency, availability, quantity FROM variants")
    catalog = {row[0]: row[1:] for row in rows}
    assert catalog["FM-1002-5K"] == (5000, "g", Decimal("1249.00"), "INR", "in_stock", None)
    assert catalog["FM-1004-6"][:2] == (1200, "ml")
    assert catalog["UB-01-F"] == (None, None, Decimal("329.00"), "INR", "in_stock", 14)
    assert catalog["SW-7001-500"] == (500, "ml", Decimal("10.00"), "INR", "out_of_stock", 0)
    assert catalog["8904335603429"] == (1000, "g", None, None, "unknown", None)

    problems = query("SELECT position, p->>'code' FROM quarantine, jsonb_array_elements(problems) p")
    assert sorted(problems) == [
        ("line 10", "invalid_unit"),
        ("line 11", "duplicate_sku"),
        ("line 9", "missing_price"),
        ("menu item 4", "missing_price"),
        ("menu item 6", "missing_value"),
        ("product 4", "invalid_unit"),
        ("product 5", "invalid_value"),
        ("product 8901499010476", "missing_value"),
        ("product 8908005144632", "invalid_unit"),
    ]
    kinds = dict(query("SELECT kind, sum(records)::int FROM model_gaps GROUP BY kind"))
    assert kinds["modifier"] == 2 and kinds["bundle"] == 2 and kinds["multi-pack"] == 3

    again = [counts(pipeline.run(db, m)) for m in merchants.values()]
    assert [(added, updated) for _, added, updated, _, _ in again] == [(0, 0)] * 4


def test_only_changed_items_are_written(db, query, tmp_path):
    feed = tmp_path / "feed.csv"
    text = (FEEDS / "nilgrove" / "freshmart.csv").read_text("utf-8")
    feed.write_text(text, "utf-8")
    shop = merchant("freshmart", feed)
    pipeline.run(db, shop)
    before = dict(query("SELECT item_id, updated_at FROM items"))

    # New price for bread, one variant of the oil is gone, and the rice loses its price.
    lines = [line for line in text.replace(",50.00,", ",52.00,").splitlines() if "FM-1003-5L" not in line]
    feed.write_text("\n".join(lines).replace('"₹1,249.00"', ""), "utf-8")
    assert counts(pipeline.run(db, shop)) == ("ok", 0, 2, 4, 4)
    after = dict(query("SELECT item_id, updated_at FROM items"))
    assert {item for item in after if after[item] != before[item]} == {"FM-1003", "FM-1009"}
    prices = dict(query("SELECT sku, price FROM variants"))
    assert prices["FM-1009-400"] == 52 and "FM-1003-5L" not in prices
    assert prices["FM-1002-5K"] == 1249  # The bad new version is in quarantine, the last good one stays.

    # A SKU moves to another item while its owner is missing, then the owner returns unchanged.
    head = "product_id,sku,name,size,price,in_stock\n"
    for rows in ("A,S1,Tea,1 kg,10,yes", "B,S1,Tea,1 kg,10,yes", "A,S1,Tea,1 kg,10,yes"):
        feed.write_text(head + rows, "utf-8")
        assert pipeline.run(db, shop).status == "ok"
    assert query("SELECT item_id FROM variants WHERE sku = 'S1'") == [("A",)]


def test_a_broken_feed_leaves_the_catalog_alone(db, query, tmp_path):
    feed = tmp_path / "feed.xml"
    product = (
        '<product id="{0}"><title>P{0}</title><offer sku="{0}"><net unit="g">5</net>'
        "<price>{1}</price><stock>1</stock></offer></product>"
    )
    full = "<catalog>" + "".join(product.format(n, 10) for n in range(2500)) + "</catalog>"
    feed.write_text(full)
    shop = merchant("stockwell", feed)
    assert counts(pipeline.run(db, shop)) == ("ok", 2500, 0, 0, 0)

    feed.write_text(full.replace(">10<", ">99<")[:-5000])  # Cut off after two batches were written.
    broken = pipeline.run(db, shop)
    assert broken.status == "failed" and "not a readable XML file" in broken.error
    feed.write_text(full.replace("<price>10", "<price>free"))
    renamed = pipeline.run(db, shop)
    assert renamed.status == "failed" and "2500 of 2500 records are bad" in renamed.error
    feed.write_text("<catalog/>")
    assert pipeline.run(db, shop).error == "the feed is empty"
    feed.unlink()
    assert "feed not found" in pipeline.run(db, shop).error

    assert query("SELECT DISTINCT price FROM variants") == [(10,)]
    assert query("SELECT count(*) FROM items") == [(2500,)]
    # The failed run still keeps its error report, and odd characters do not stop a feed.
    assert query("SELECT count(*) FROM quarantine") == [(2500,)]
    menu = tmp_path / "menu.json"
    portion = {"id": "x", "price_paise": 100}
    menu.write_text(json.dumps({"menu": [{"id": "1", "name": "a\0b\ud800", "portions": [portion]}, "oops"]}))
    assert counts(pipeline.run(db, merchant("urbanbites", menu))) == ("ok", 1, 0, 0, 1)


def test_late_merchants_raise_one_alert_within_15_minutes(db, query, tmp_path):
    feed = tmp_path / "feed.csv"
    shutil.copy(FEEDS / "nilgrove" / "freshmart.csv", feed)
    shops = [merchant("freshmart", feed)]
    results, alerts = watcher.tick(db, shops)
    assert results[0].status == "ok" and not alerts
    due = query("SELECT last_update_at FROM merchants")[0][0] + timedelta(minutes=60)

    def tick(minutes, send=None):
        return watcher.tick(db, shops, due + timedelta(minutes=minutes), send)

    sent = []

    def offline(alert):
        raise OSError("webhook is down")

    assert tick(4, sent.append) == ([], [])  # In the grace period, and the old file is not read again.
    tick(9, offline)
    assert not sent
    tick(14, sent.append)
    tick(19, sent.append)
    assert [alert["state"] for alert in sent] == ["late"]

    feed.write_text("wrong,columns\n1,2\n")  # A broken delivery is read once and does not count as an update.
    assert tick(24, sent.append)[0][0].status == "failed"
    assert tick(29, sent.append) == ([], [])
    shutil.copy(FEEDS / "nilgrove" / "freshmart.csv", feed)
    stamp = feed.stat().st_mtime + 1
    os.utime(feed, (stamp, stamp))
    results, _ = watcher.tick(db, shops, send=sent.append)
    assert results[0].status == "ok"
    assert [alert["state"] for alert in sent] == ["late", "recovered"]


def test_live_api_pages_and_retries(db, monkeypatch):
    products = [{"code": f"{n:013}", "product_name": f"Food {n}", "quantity": "2 x 50 g"} for n in range(150)]
    requests = []

    class Api(BaseHTTPRequestHandler):
        def do_GET(self):
            query = parse_qs(urlsplit(self.path).query)
            requests.append((query["page"][0], query["tag"][0], self.headers["User-Agent"]))
            fail = len(requests) == 2
            page = int(query["page"][0])
            body = {"count": 150, "products": products[(page - 1) * 100 : page * 100]}
            self.send_response(503 if fail else 200)
            self.end_headers()
            self.wfile.write(b"" if fail else json.dumps(body).encode())

        def log_message(self, *args):
            pass

    monkeypatch.setattr(openfoodfacts, "PAUSE", 0)
    monkeypatch.setattr(download, "PAUSE", 0)
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    server = HTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        source = f"http://127.0.0.1:{server.server_port}/search?tag=oats"
        assert counts(pipeline.run(db, merchant("openfoodfacts", source))) == ("ok", 150, 0, 0, 0)
    finally:
        server.shutdown()
        server.server_close()
    assert [request[:2] for request in requests] == [("1", "oats"), ("2", "oats"), ("2", "oats")]
    assert "catalog-ingest" in requests[0][2]


def test_api_keys_stay_private(db, query, monkeypatch, tmp_path, capsys):
    key = secrets.token_hex(16)
    received = []

    class Partner(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append((self.server.server_port, self.headers["Authorization"]))
            allowed = self.headers["Authorization"] == f"Bearer {key}"
            moved = self.path == "/moved"
            self.send_response(302 if moved else 200 if allowed else 401)
            if moved:
                self.send_header("Location", f"http://127.0.0.1:{other.server_port}/freshmart.csv")
            self.end_headers()
            if allowed and not moved:
                self.wfile.write((FEEDS / "nilgrove" / self.path[1:]).read_bytes())

        def log_message(self, *args):
            pass

    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.delenv("NILGROVE_API_KEY", raising=False)
    partner, other = HTTPServer(("127.0.0.1", 0), Partner), HTTPServer(("127.0.0.1", 0), Partner)
    for server in (partner, other):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{partner.server_port}"

    def settings(source, extra='api_key_env = "NILGROVE_API_KEY"', connector="freshmart"):
        path = tmp_path / "merchants.toml"
        lines = ["[merchants.shop]", f'connector = "{connector}"', f'source = "{source}"', "every_minutes = 60", extra]
        path.write_text("\n".join(lines))
        return ["--config", str(path)]

    try:
        # Without the key nothing is sent. With it in .env, all three formats load over HTTP.
        assert cli.main([*settings(f"{address}/freshmart.csv"), "run"]) == 1
        assert not received
        (tmp_path / ".env").write_text(f"NILGROVE_API_KEY={key}\n")
        for connector, file in (("freshmart", "csv"), ("urbanbites", "json"), ("stockwell", "xml")):
            assert cli.main([*settings(f"{address}/{connector}.{file}", connector=connector), "run"]) == 0

        # The key does not follow a redirect, does not go to another address and is not sent without encryption.
        assert cli.main([*settings(f"{address}/moved"), "run"]) == 1
        cli.main(
            [
                *settings(f"{address}/freshmart.csv"),
                "run",
                "shop",
                "--source",
                f"http://127.0.0.1:{other.server_port}/x",
            ]
        )
        assert [sent for port, sent in received if port == other.server_port] == [None]
        assert cli.main([*settings("http://shop.example/feed.csv"), "run"]) == 1

        # Keys written into the settings are refused without repeating them.
        for source, extra in (("feed.csv", f'api_key = "{key}"'), (f"https://shop.example/?api_key={key}", "")):
            with pytest.raises(SystemExit):
                cli.main([*settings(source, extra), "run"])

        # An error that contains the key is hidden before it is shown or stored.
        def leak(self):
            raise RuntimeError(f"cannot connect with {key}")

        monkeypatch.setattr(CONNECTORS["freshmart"], "records", leak)
        assert cli.main([*settings("feed.csv"), "run"]) == 1
    finally:
        os.environ.pop("NILGROVE_API_KEY", None)
        for server in (partner, other):
            server.shutdown()
            server.server_close()

    output = capsys.readouterr()
    errors = [error for (error,) in query("SELECT error FROM runs WHERE error IS NOT NULL")]
    assert key not in output.out + output.err + str(errors)
    assert "RuntimeError: cannot connect with [hidden]" in errors
    assert any("only sent over https" in error for error in errors)
    assert any("redirects to another address" in error for error in errors)


def test_a_new_format_needs_one_class(db, query, monkeypatch, tmp_path):
    class PipeSeparated(Connector):
        name = "pipes"
        mapped = frozenset({"id", "name", "price"})

        def records(self):
            for number, line in enumerate(Path(self.source).read_text().splitlines(), 1):
                yield f"line {number}", dict(zip(("id", "name", "price", "aisle"), line.split("|"), strict=False))

        def to_item(self, raw):
            variant = {"sku": raw["id"], "price": self.price(raw["price"])}
            return {"item_id": raw["id"], "name": raw["name"], "variants": [variant]}

    monkeypatch.setitem(CONNECTORS, "pipes", PipeSeparated)
    feed = tmp_path / "feed.txt"
    feed.write_text("1|Salt|20|A4\n2|Pepper\n")
    assert counts(pipeline.run(db, merchant("pipes", feed))) == ("ok", 1, 0, 0, 1)
    assert query("SELECT field FROM model_gaps") == [("aisle",)]


def test_command_line(db, capsys, tmp_path, monkeypatch):
    assert cli.main(["run"]) == 0
    assert cli.main(["run", "stockwell", "--source", str(tmp_path / "nothing.xml")]) == 1
    report = tmp_path / "report.csv"
    assert cli.main(["quarantine", "freshmart", "--csv", str(report)]) == 0
    assert "FM-1006-250 has no price" in report.read_text("utf-8-sig")
    capsys.readouterr()
    for command, expected in {
        "status": "feed not found",
        "quarantine": "unknown unit 'bunch'",
        "gaps": "combo_items",
    }.items():
        assert cli.main([command]) == 0
        assert expected in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["run", "nobody"])
    monkeypatch.setenv("PGPORT", "1")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert cli.main(["status"]) == 2
