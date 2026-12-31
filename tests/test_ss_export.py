import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import collector


class ShadowsocksTests(unittest.TestCase):
    def test_legacy_and_sip002_share_one_outbound(self):
        auth = "aes-256-gcm:p@ss:word"
        endpoint = "[2001:db8::1]:443"
        legacy = base64.b64encode((auth + "@" + endpoint).encode()).decode()
        a = collector.parse("ss://" + legacy + "#old")
        b = collector.parse("ss://aes-256-gcm:p%40ss%3Aword@" + endpoint + "/")
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(a["outbound"], {
            "protocol": "shadowsocks",
            "settings": dict(address="2001:db8::1", port=443,
                             method="aes-256-gcm", password="p@ss:word"),
        })
        self.assertEqual(collector.parse(a["uri"]), a)

    def test_unsupported_links(self):
        for uri in ("vmess://example", "ss://invalid", "ss://aes-128-gcm:x@host:0",
                    "ss://aes-128-gcm:x@host:443/?plugin=obfs-local"):
            with self.assertRaises(ValueError):
                collector.parse(uri)
        self.assertEqual(collector.extract_telegram_uris("vmess://example"), [])

    def test_subscription(self):
        node = collector.parse("ss://aes-128-gcm:test@example.org:443")
        link = collector.flag_link(node["uri"], "🇩🇪")
        with tempfile.TemporaryDirectory() as tmp, patch.object(collector, "OUT", Path(tmp)):
            collector.write_sub("mix-all", ["vmess://example", link, link])
            raw = base64.b64decode(Path(tmp, "mix-all.txt").read_bytes(), validate=True)
            self.assertEqual(raw, Path(tmp, "mix-all-plain.txt").read_bytes())
            self.assertEqual(raw.decode(), link + "\n")
            self.assertEqual(collector.parse(link)["outbound"], node["outbound"])
