# ConfigsHUB-VLESS

A subscription collector for VLESS and VMess. Sources: PersianVPNHub, @getthiskeynow, @Outline_ir, @SimChin_ir, and @kalafbooster public Telegram previews, plus the 13 configured public raw subscriptions. The tested sources are filtered to Germany (DE) and Turkey (TR); @kalafbooster is explicitly appended to the final mixed subscription without connection or Xray checks.

## Additional subscriptions

The collector uses these direct feeds. Results are geolocated and grouped into Germany and Turkey outputs. The Germany and Turkey country filter and the four-of-six Xray check apply to all of them. The report lists supported links before deduplication under `source_stats.subscriptions`.

- [0xRadikal/Free-v2ray-Configs](https://raw.githubusercontent.com/0xRadikal/Free-v2ray-Configs/main/Countries/Germany.txt)
- [SoliSpirit/v2ray-configs](https://raw.githubusercontent.com/SoliSpirit/v2ray-configs/main/Countries/Germany.txt)
- [barry-far/V2ray-Config](https://raw.githubusercontent.com/barry-far/V2ray-Config/main/All_Configs_Sub.txt)
- [Sword-Saint69/VPNS](https://raw.githubusercontent.com/Sword-Saint69/VPNS/main/vpn_checked/alive.txt)
- [MohammadBahemmat/V2ray-Collector](https://raw.githubusercontent.com/MohammadBahemmat/V2ray-Collector/main/all_servers.txt)
- [Diversan313/apex-parser](https://raw.githubusercontent.com/Diversan313/apex-parser/main/subs/main/alive_plain_full.txt)
- [SoliSpirit/SolVPN](https://raw.githubusercontent.com/SoliSpirit/SolVPN/main/Countrys/Germany.txt)
- [10ium/VpnClashFaCollector](https://raw.githubusercontent.com/10ium/VpnClashFaCollector/main/sub/all/mixed.txt)
- [rekt0ro/ProxyRift](https://raw.githubusercontent.com/rekt0ro/ProxyRift/main/subscriptions/all.txt)
- [linspisokobhod/linspisokobhod.github.io](https://raw.githubusercontent.com/linspisokobhod/linspisokobhod.github.io/main/sub/ALL.txt)

## Telegram sources
The collector fetches the public previews `https://t.me/s/persianvpnhub`, `https://t.me/s/getthiskeynow`, `https://t.me/s/Outline_ir`, `https://t.me/s/SimChin_ir`, and `https://t.me/s/kalafbooster` independently. Each channel uses the latest 50-page rolling window. Per-channel page/post/link counts are recorded in `sub/report.json`. If a channel has no parseable public posts, a source-specific warning is recorded; private or inaccessible channels are not bypassed.

## Unverified final-subscription source
`@kalafbooster` is a deliberate exception: parseable VLESS/VMess entries from its latest 50 public Telegram pages are appended to `sub/mix-all.txt` without TCP, GeoIP, or Xray checks and without the Germany country filter. They are still format-parsed and deduplicated against the rest of the final subscription; malformed or unsupported entries are not published. `sub/report.json` reports `unverified_source_configs`, `unverified_added_to_final`, and `final_subscription`. The split `vless-all` / `vmess-all` and country-specific outputs remain Xray-tested only.

## All collected unique subscription
`sub/all-unique.txt` is a Base64 subscription containing every parsed, semantically unique VLESS/VMess configuration collected from all configured Telegram and raw subscription sources. It is not limited by the Germany country filter or Xray acceptance; TCP/Xray-failed configurations are included. `sub/all-unique-plain.txt` contains the same entries as plain URI lines. Unsupported URI formats that cannot be parsed as VLESS/VMess are excluded and listed in `sub/unsupported.json`.

## Checks
1. TCP connect (4s timeout, 100 workers).
2. Real Xray proxy checks against https://www.instagram.com/ (8s each). Germany uses 5 attempts with at least 2 successes. Xray is started once per node and reused for all probes.
3. `vless-under-300ms.txt` contains accepted VLESS nodes whose mean successful end-to-end runner check is strictly below 300ms.

Remarks are replaced with country flags. Subscription files are Base64; matching `*-plain.txt` files are plain URI lists. `sub/report.json` records per-node TCP/Xray timings, HTTP statuses, errors, country, and acceptance reason.

## Telegram rolling window
Every run starts from the newest public post in each channel and reads backward through at most the latest 50 pages per channel. The window is recalculated from the newest page on every run: if 5 new pages appear, the next run contains those 5 new pages plus the newest 45 previously covered pages, while the 5 oldest pages fall outside the window. Pages outside the latest 50 are not processed. Per-channel page IDs and counts are recorded in `sub/report.json`.

## Duplicate prevention
Before country filtering and Xray checks, the collector removes entries with the same effective Xray outbound configuration. It ignores display remarks and URI query ordering, and compares resolved destination IPs when available. The same UUID on different servers is retained; configurations with different effective transport or security settings are not merged. The report records `semantic_duplicates` and `unique_configs`.

## Run
Requires Python 3.11+, Xray-core and curl on PATH. The workflow verifies the downloaded Xray release archive against the SHA-256 digest published by GitHub Releases:
```sh
python -m pip install -r requirements.txt
python collector.py
```

GitHub Actions runs every three hours at minute 17 UTC, and supports manual dispatch.

## Notes
Country is inferred from server IP geolocation and can be inaccurate. GeoIP failures are recorded in `sub/report.json`; if every lookup fails, the workflow fails rather than publishing an empty result as a successful run. Only globally routable IP addresses are eligible for TCP and Xray checks. Only Germany is allowed. Xray latency is measured from the GitHub runner through the proxy; it is not a user's local ping. Unsupported URI formats are reported separately and are not automatically declared dead. This initial implementation does not include Check-host's Iran-node test; do not interpret runner checks as VLESS handshakes from Iran.

## KalafBooster channel extraction
The collector scans the latest 50 public pages of `@kalafbooster`. Its VLESS/VMess entries are appended to the final mixed subscription without TCP, GeoIP, or Xray checks. The Telegram parser also recovers a URL-encoded VMess URI when it is concatenated into a VLESS remark. These entries are still syntax-parsed and deduplicated.
