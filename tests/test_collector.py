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
