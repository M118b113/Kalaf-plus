import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import collector


class VMessExportTest(unittest.TestCase):
    def test_subscription(self):
        data = dict(add="example.org", port="443", id="00000000-0000-4000-8000-000000000001",
                    net="ws", path="/test", tls="tls", ps="old")
        uri = "vmess://" + base64.b64encode(json.dumps(data).encode()).decode().rstrip("=")
        with tempfile.TemporaryDirectory() as tmp, patch.object(collector, "OUT", Path(tmp)):
            for name, link, label in [
                ("mix-all", collector.flag_link(uri + "#old", "🇩🇪"), "🇩🇪"),
                ("all-unique", uri + "#new%20name", "new name"),
            ]:
                collector.write_sub(name, [link])
                raw = base64.b64decode(Path(tmp, name + ".txt").read_bytes(), validate=True)
                self.assertEqual(raw, Path(tmp, name + "-plain.txt").read_bytes())
                encoded = raw.decode().strip().removeprefix("vmess://")
                self.assertEqual(json.loads(base64.b64decode(encoded, validate=True)), dict(data, ps=label))
            with self.assertRaises(ValueError):
                collector.write_sub("mix-all", [uri + "#bad"])
        self.assertEqual(collector.flag_link("vless://example#old", "a b"), "vless://example#a%20b")
