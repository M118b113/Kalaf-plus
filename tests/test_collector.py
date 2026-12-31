import unittest
from unittest.mock import patch

import collector



class TelegramParserTests(unittest.TestCase):
    def test_parser_matches_channel_username_case_insensitively(self):
        html = """
        <div class="tgme_widget_message" data-post="simchin_ir/990">
          <div class="tgme_widget_message_text">
            <pre>vless://11111111-1111-4111-8111-111111111111@example.com:443?security=tls</pre>
          </div>
        </div>
        """
        parser = collector.TelegramPostParser("SimChin_ir")
        parser.feed(html)
        parser.close()
        self.assertEqual(len(parser.posts), 1)
        self.assertEqual(parser.posts[0]["id"], 990)

    def test_parser_supports_simchin_ir_channel(self):
        html = """
        <div class="tgme_widget_message" data-post="SimChin_ir/989">
          <div class="tgme_widget_message_text">
            <pre>vless://11111111-1111-4111-8111-111111111111@example.com:443?security=tls</pre>
          </div>
        </div>
        """
        parser = collector.TelegramPostParser("SimChin_ir")
        parser.feed(html)
        parser.close()
        self.assertEqual(len(parser.posts), 1)
        self.assertEqual(parser.posts[0]["id"], 989)
        self.assertIn("vless://", "".join(parser.posts[0]["parts"]))

    def test_parser_supports_outline_ir_channel(self):
        html = """
        <div class="tgme_widget_message" data-post="Outline_ir/988">
          <div class="tgme_widget_message_text">
            <pre>vmess://eyJhZGQiOiJleGFtcGxlLmNvbSIsInBvcnQiOiI0NDMiLCJpZCI6IjExMTExMTExLTExMTEtNDExMS04MTExLTExMTExMTExMTExMSJ9</pre>
          </div>
        </div>
        """
        parser = collector.TelegramPostParser("Outline_ir")
        parser.feed(html)
        parser.close()
        self.assertEqual(len(parser.posts), 1)
        self.assertEqual(parser.posts[0]["id"], 988)
        self.assertIn("vmess://", "".join(parser.posts[0]["parts"]))

    def test_parser_supports_additional_public_channel(self):
        html = """
        <div class="tgme_widget_message" data-post="getthiskeynow/987">
          <div class="tgme_widget_message_text">
            <pre>vless://11111111-1111-4111-8111-111111111111@example.com:443?security=tls</pre>
          </div>
        </div>
        """
        parser = collector.TelegramPostParser("getthiskeynow")
        parser.feed(html)
        parser.close()
        self.assertEqual(len(parser.posts), 1)
        self.assertEqual(parser.posts[0]["id"], 987)
        self.assertIn("vless://", "".join(parser.posts[0]["parts"]))

    def test_parser_supports_kalafbooster_channel(self):
        html = """
        <div class="tgme_widget_message" data-post="kalafbooster/986">
          <div class="tgme_widget_message_text">
            <pre>vless://11111111-1111-4111-8111-111111111111@example.com:443?security=tls</pre>
          </div>
        </div>
        """
        parser = collector.TelegramPostParser("kalafbooster")
        parser.feed(html)
        parser.close()
        self.assertEqual(len(parser.posts), 1)
        self.assertEqual(parser.posts[0]["id"], 986)
        self.assertIn("vless://", "".join(parser.posts[0]["parts"]))

    def test_parser_captures_uri_when_telegram_wrapper_closes_early(self):
        html = """
        <div class="tgme_widget_message" data-post="kalafbooster/985">
          <div class="tgme_widget_message_text"></div>
          <p>vless://11111111-1111-4111-8111-111111111111@example.com:443?security=tls</p>
        </div>
        """
        parser = collector.TelegramPostParser("kalafbooster")
        parser.feed(html)
        parser.close()
        body = "".join(parser.posts[0]["parts"])
        self.assertIn("vless://", body)

    def test_extract_telegram_uris_recovers_embedded_url_encoded_vmess(self):
        payload = "eyJhZGQiOiJleGFtcGxlLmNvbSIsInBvcnQiOiI0NDMiLCJpZCI6IjExMTExMTExLTExMTEtNDExMS04MTExLTExMTExMTExMTExMSJ9"
        mixed = (
            "vless://11111111-1111-4111-8111-111111111111@example.com:443"
            "?security=tls#%40outline\\\\_irvmess%3A%2F%2F" + payload + "%D9%85"
        )
        found = collector.extract_telegram_uris(mixed)
        self.assertEqual(len(found), 2)
        self.assertTrue(found[0].startswith("vless://"))
        self.assertTrue(found[1].startswith("vmess://"))
        self.assertEqual(collector.parse_vmess(found[1])[0], "example.com")

    def test_six_links_with_breaks_encoded_vmess_and_duplicate_anchor(self):
        links = [f"vless://11111111-1111-4111-8111-111111111111@node{i}.example.com:443#tag" for i in range(5)]
        payload = "eyJhZGQiOiJleGFtcGxlLmNvbSIsInBvcnQiOiI0NDMiLCJpZCI6IjExMTExMTExLTExMTEtNDExMS04MTExLTExMTExMTExMTExMSJ9"
        body = (links[0] + "<br/>" + links[1] + links[2] + "<br>" + links[3]
                + "vmess%3A%2F%2F" + payload + "%D9%85" + links[4]
                + f'<a href="{links[0]}">Duplicate</a>')
        page = ('<div class="tgme_widget_message" data-post="kalafbooster/7">'
                f'<div class="tgme_widget_message_text">{body}</div></div>')
        with patch.object(collector, "fetch", side_effect=[page, ""]):
            result, errors, stats = collector.telegram("kalafbooster")
        self.assertEqual(errors, [])
        self.assertEqual(result, links[:4] + ["vmess://" + payload, links[4]])
        self.assertEqual((stats["vless_links"], stats["vmess_links"]), (5, 1))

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

class SemanticDeduplicationTests(unittest.TestCase):
    UUID = "11111111-1111-4111-8111-111111111111"

    def test_kalafbooster_is_registered_as_an_untested_source(self):
        self.assertIn("kalafbooster", collector.TG_SOURCES)
        self.assertIn("kalafbooster", collector.UNTESTED_TG_SOURCES)

    def test_untested_source_nodes_skip_the_testable_collection(self):
        normal = collector.parse(
            f"vless://{self.UUID}@normal.example:443?security=tls&sni=front.example"
        )
        bypassed = collector.parse(
            f"vless://{self.UUID}@bypass.example:443?security=tls&sni=front.example"
        )
        checked, untested = collector.split_untested_nodes(
            [normal, bypassed], {bypassed["id"]}
        )
        self.assertEqual([n["id"] for n in checked], [normal["id"]])
        self.assertEqual([n["id"] for n in untested], [bypassed["id"]])

    def test_final_subscription_keeps_bypassed_nodes_and_deduplicates(self):
        accepted = collector.parse(
            f"vless://{self.UUID}@same.example:443?security=tls&sni=front.example#accepted"
        )
        duplicate = collector.parse(
            f"vless://{self.UUID}@same.example:443?security=tls&sni=front.example#bypass"
        )
        bypass_only = collector.parse(
            f"vless://{self.UUID}@bypass.example:443?security=tls&sni=front.example"
        )
        merged, duplicates = collector.merge_final_nodes(
            [accepted], [duplicate, bypass_only]
        )
        self.assertEqual(len(merged), 2)
        self.assertEqual(duplicates, 1)
        self.assertEqual(merged[0]["uri"], accepted["uri"])

    def test_query_order_and_remarks_do_not_create_duplicates(self):
        first = (
            f"vless://{self.UUID}@one.example:443?"
            "security=reality&pbk=public-key&sid=1234&sni=front.example&"
            "fp=chrome&type=tcp&flow=xtls-rprx-vision#first"
        )
        second = (
            f"vless://{self.UUID}@one.example:443?"
            "flow=xtls-rprx-vision&type=tcp&fp=chrome&sni=front.example&"
            "sid=1234&pbk=public-key&security=reality#second"
        )
        unique, duplicates = collector.dedupe_nodes(
            [collector.parse(first), collector.parse(second)]
        )
        self.assertEqual(len(unique), 1)
        self.assertEqual(duplicates, 1)

    def test_same_uuid_on_different_servers_is_kept(self):
        first = f"vless://{self.UUID}@one.example:443?security=tls&sni=front.example"
        second = f"vless://{self.UUID}@two.example:443?security=tls&sni=front.example"
        nodes = [
            collector.parse(first) | {"ip": "1.1.1.1"},
            collector.parse(second) | {"ip": "8.8.8.8"},
        ]
        unique, duplicates = collector.dedupe_nodes(nodes, use_resolved_ip=True)
        self.assertEqual(len(unique), 2)
        self.assertEqual(duplicates, 0)

    def test_aliases_to_same_resolved_xray_endpoint_are_deduplicated(self):
        first = f"vless://{self.UUID}@one.example:443?security=reality&pbk=key&sid=1234&sni=front.example"
        second = f"vless://{self.UUID}@two.example:443?security=reality&pbk=key&sid=1234&sni=front.example"
        nodes = [
            collector.parse(first) | {"ip": "1.1.1.1"},
            collector.parse(second) | {"ip": "1.1.1.1"},
        ]
        unique, duplicates = collector.dedupe_nodes(nodes, use_resolved_ip=True)
        self.assertEqual(len(unique), 1)
        self.assertEqual(duplicates, 1)

    def test_different_reality_sni_is_not_deduplicated(self):
        first = f"vless://{self.UUID}@one.example:443?security=reality&pbk=key&sid=1234&sni=front-one.example"
        second = f"vless://{self.UUID}@two.example:443?security=reality&pbk=key&sid=1234&sni=front-two.example"
        nodes = [
            collector.parse(first) | {"ip": "1.1.1.1"},
            collector.parse(second) | {"ip": "1.1.1.1"},
        ]
        unique, duplicates = collector.dedupe_nodes(nodes, use_resolved_ip=True)
        self.assertEqual(len(unique), 2)
        self.assertEqual(duplicates, 0)


class MainSubscriptionRankingTests(unittest.TestCase):
    def make_node(self, node_id, latency):
        return {"id": node_id, "xray_avg_ms": latency}

    def test_only_100_fastest_verified_nodes_are_selected(self):
        self.assertEqual(collector.MAIN_SUB_LIMIT, 100)
        nodes = [self.make_node(f"node-{i:02d}", 1000 - i) for i in range(120)]
        ranked = collector.rank_main_subscription(nodes)
        self.assertEqual(len(ranked), 100)
        self.assertEqual(ranked[0]["id"], "node-119")
        self.assertEqual(ranked[-1]["id"], "node-20")

    def test_nodes_without_measured_average_are_excluded(self):
        nodes = [self.make_node("fast", 90), self.make_node("unknown", None),
                 self.make_node("also-fast", 80)]
        ranked = collector.rank_main_subscription(nodes)
        self.assertEqual([node["id"] for node in ranked], ["also-fast", "fast"])

    def test_equal_latencies_have_deterministic_order(self):
        nodes = [self.make_node("z-node", 100), self.make_node("a-node", 100)]
        ranked = collector.rank_main_subscription(nodes)
        self.assertEqual([node["id"] for node in ranked], ["a-node", "z-node"])

    def test_untested_nodes_are_not_added_to_ranked_main_subscription(self):
        accepted = [self.make_node("tested", 120)]
        untested = [self.make_node("untested", 1)]
        ranked = collector.rank_main_subscription(accepted)
        self.assertEqual([node["id"] for node in ranked], ["tested"])


class CountryPolicyTests(unittest.TestCase):
    def test_primary_xray_policy_is_four_of_five(self):
        self.assertEqual(collector.TESTS, 5)
        self.assertEqual(collector.MIN_OK, 4)

    def test_germany_uses_default_threshold(self):
        self.assertEqual(collector.country_test_policy("DE"),
                         {"attempts": collector.TESTS, "minimum_successes": collector.MIN_OK})

    def test_germany_and_turkey_are_allowed(self):
        self.assertEqual(set(collector.FLAGS), {"DE", "TR"})

    def test_turkey_uses_default_threshold(self):
        self.assertEqual(collector.country_test_policy("TR"),
                         {"attempts": collector.TESTS, "minimum_successes": collector.MIN_OK})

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
