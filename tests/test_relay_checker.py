import unittest
from unittest.mock import patch

import relay_checker


class RelayChainTests(unittest.TestCase):
    def test_target_outbound_is_chained_through_relay(self):
        target = {
            "protocol": "vless",
            "settings": {"address": "target.example", "port": 443},
            "streamSettings": {"network": "tcp"},
        }
        relay = {
            "protocol": "vless",
            "settings": {"address": "relay.example", "port": 443},
            "streamSettings": {"network": "tcp"},
        }
        outbounds = relay_checker.make_chained_outbounds(target, relay)
        self.assertEqual(outbounds[0]["streamSettings"]["sockopt"]["dialerProxy"],
                         "relay-check-upstream")
        self.assertEqual(outbounds[1]["tag"], "relay-check-upstream")
        self.assertNotIn("dialerProxy", outbounds[1]["streamSettings"].get("sockopt", {}))
        self.assertEqual(outbounds[2]["protocol"], "freedom")

    def test_existing_sockopt_is_preserved(self):
        target = {
            "protocol": "shadowsocks",
            "settings": {},
            "streamSettings": {"sockopt": {"tcpFastOpen": True}},
        }
        relay = {"protocol": "vless", "settings": {}, "streamSettings": {}}
        outbounds = relay_checker.make_chained_outbounds(target, relay)
        sockopt = outbounds[0]["streamSettings"]["sockopt"]
        self.assertTrue(sockopt["tcpFastOpen"])
        self.assertEqual(sockopt["dialerProxy"], "relay-check-upstream")

    def test_two_of_five_is_accepted(self):
        checks = [{"ok": True}, {"ok": False}, {"ok": True},
                  {"ok": False}, {"ok": False}]
        self.assertTrue(relay_checker.evaluate_acceptance(checks, minimum=2))

    def test_one_of_five_is_rejected(self):
        checks = [{"ok": True}, {"ok": False}, {"ok": False},
                  {"ok": False}, {"ok": False}]
        self.assertFalse(relay_checker.evaluate_acceptance(checks, minimum=2))

    def test_five_of_five_is_accepted(self):
        checks = [{"ok": True}] * 5
        self.assertTrue(relay_checker.evaluate_acceptance(checks, minimum=2))

    def test_private_relay_addresses_are_rejected(self):
        with patch("relay_checker.socket.getaddrinfo", return_value=[
            (2, 1, 6, "", ("127.0.0.1", 0))
        ]):
            self.assertIsNone(relay_checker.public_ip_for_host("relay.internal"))


if __name__ == "__main__":
    unittest.main()
