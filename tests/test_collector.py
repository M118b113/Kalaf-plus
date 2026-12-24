import unittest
from unittest.mock import patch

import collector


class PublicAddressTests(unittest.TestCase):
    def test_public_ipv4_is_allowed(self):
        self.assertTrue(collector.is_public_ip("1.1.1.1"))

    def test_private_and_loopback_are_rejected(self):
        for address in ("127.0.0.1", "10.0.0.1", "192.168.1.10", "169.254.1.1"):
            with self.subTest(address=address):
                self.assertFalse(collector.is_public_ip(address))

    def test_v2rayng_link_normalizes_query_and_uses_ascii_label(self):
        uri = "vless://11111111-1111-1111-1111-111111111111@example.com:443?&security=reality&pbk=abc#%F0%9F%87%A9%F0%9F%87%AA"
        result = collector.v2rayng_link(uri, 1)
        self.assertTrue(result.startswith("vless://"))
        self.assertIn("?security=reality&pbk=abc", result)
        self.assertTrue(result.endswith("#Kalaf-VLESS-01"))
        self.assertNotIn("?&", result)
        self.assertNotIn("%F0%9F", result)

    def test_v2rayng_vmess_scheme_is_preserved(self):
        uri = "vmess://eyJhZGQiOiJleGFtcGxlLmNvbSIsInBvcnQiOiI0NDMiLCJpZCI6IjExMTExMTExLTExMTEtMTExMS0xMTExLTExMTExMTExMTExMSJ9"
        result = collector.v2rayng_link(uri, 2)
        self.assertTrue(result.startswith("vmess://"))
        self.assertTrue(result.endswith("#Kalaf-VMESS-02"))

    def test_tcp_does_not_connect_to_private_resolution(self):
        node = {"host": "internal.example", "port": 443}
        with patch("collector.socket.getaddrinfo", return_value=[
            (2, 1, 6, "", ("127.0.0.1", 443))
        ]), patch("collector.socket.create_connection") as connect:
            result = collector.tcp(node)
        self.assertFalse(result["tcp_ok"])
        connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
