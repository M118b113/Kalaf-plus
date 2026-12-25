import unittest
from unittest.mock import patch

import collector



class TelegramParserTests(unittest.TestCase):
    def test_void_html_tags_do_not_end_message_text(self):
        html = """
        <div class="tgme_widget_message" data-post="persianvpnhub/123">
          <div class="tgme_widget_message_text">
            <b>VLESS</b><br/>
            <pre>vless://11111111-1111-4111-8111-111111111111@example.com:443?security=tls</pre>
            <br><i>VMess</i>
            <pre>vmess://eyJhZGQiOiJleGFtcGxlLmNvbSIsInBvcnQiOiI0NDMiLCJpZCI6IjExMTExMTExLTExMTEtNDExMS04MTExLTExMTExMTExMTExMSJ9</pre>
          </div>
        </div>
        """
        parser = collector.TelegramPostParser()
        parser.feed(html)
        parser.close()
        self.assertEqual(len(parser.posts), 1)
        body = "".join(parser.posts[0]["parts"])
        self.assertIn("vless://", body)
        self.assertIn("vmess://", body)
        self.assertEqual(parser.text_depth, 0)

    def test_void_tags_inside_message_keep_later_posts_separate(self):
        html = """
        <div class="tgme_widget_message" data-post="persianvpnhub/124">
          <div class="tgme_widget_message_text">before<br/>vless://example.com:443</div>
        </div>
        <div class="tgme_widget_message" data-post="persianvpnhub/125">
          <div class="tgme_widget_message_text">vmess://example.com</div>
        </div>
        """
        parser = collector.TelegramPostParser()
        parser.feed(html)
        parser.close()
        self.assertEqual([p["id"] for p in parser.posts], [124, 125])
        self.assertIn("vless://", "".join(parser.posts[0]["parts"]))
        self.assertIn("vmess://", "".join(parser.posts[1]["parts"]))

class CountryPolicyTests(unittest.TestCase):
    def test_new_countries_use_strict_netherlands_threshold(self):
        for country in ("AT", "JP", "AE", "GB"):
            with self.subTest(country=country):
                self.assertEqual(
                    collector.country_test_policy(country),
                    {"attempts": 7, "minimum_successes": 6},
                )
                self.assertIn(country, collector.FLAGS)
        default = collector.country_test_policy("DE")
        self.assertEqual(default, {"attempts": collector.TESTS,
                                   "minimum_successes": collector.MIN_OK})

    def test_netherlands_and_iran_are_not_allowed(self):
        self.assertNotIn("NL", collector.FLAGS)
        self.assertNotIn("IR", collector.FLAGS)
        self.assertIn("DE", collector.FLAGS)
        self.assertIn("TR", collector.FLAGS)

class GeoProviderTests(unittest.TestCase):
    def test_country_is_bulk_response_maps_ip_to_country(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self):
                return b'[{"ip":"1.1.1.1","country":"AU"},{"ip":"8.8.8.8","country":"US"}]'
        with patch("collector.urllib.request.urlopen", return_value=Response()) as urlopen:
            result, errors = collector.geo(["1.1.1.1", "8.8.8.8"])
        self.assertEqual(result, {"1.1.1.1": "AU", "8.8.8.8": "US"})
        self.assertEqual(errors, [])
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.country.is/")
        self.assertEqual(request.get_method(), "POST")

    def test_country_is_failure_uses_ip_api_fallback(self):
        class Response:
            def __init__(self, body): self.body = body
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return self.body
        def fake_urlopen(request, timeout):
            if request.full_url == "https://api.country.is/":
                raise TimeoutError("primary timed out")
            return Response(b'[{"status":"success","query":"1.1.1.1","countryCode":"AU"}]')
        with patch("collector.urllib.request.urlopen", side_effect=fake_urlopen), patch("collector.time.sleep"):
            result, errors = collector.geo(["1.1.1.1"])
        self.assertEqual(result, {"1.1.1.1": "AU"})
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["provider"], "country.is")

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
