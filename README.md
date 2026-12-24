# ConfigsHUB-VLESS

A subscription collector for VLESS and VMess. Sources: PersianVPNHub Telegram preview and the three configured public raw subscriptions. Only nodes geolocated to Germany (DE) or Turkey (TR) are considered.

## Checks
1. TCP connect (4s timeout, 100 workers).
2. Up to five real Xray proxy checks against https://www.gstatic.com/generate_204 (8s each). A node is accepted only with at least 3 successful checks.
3. `vless-under-300ms.txt` contains accepted VLESS nodes whose mean successful end-to-end runner check is strictly below 300ms.

Remarks in the standard feeds are replaced with country flags. Subscription files are Base64; matching `*-plain.txt` files are plain URI lists. For v2rayNG, use `sub/v2rayng.txt` (Base64) or `sub/v2rayng-plain.txt` (plain URI list); this feed uses simple ASCII profile names and normalized URI query strings. `sub/report.json` records per-node TCP/Xray timings, HTTP statuses, errors, country, and acceptance reason.

## Run
Requires Python 3.11+, Xray-core and curl on PATH. The workflow verifies the downloaded Xray release archive against the SHA-256 digest published by GitHub Releases:
```sh
python -m pip install -r requirements.txt
python collector.py
```

GitHub Actions runs every three hours at minute 00 UTC, and supports manual dispatch.

## Notes
Country is inferred from server IP geolocation and can be inaccurate. GeoIP failures are recorded in `sub/report.json`; if every lookup fails, the workflow fails rather than publishing an empty result as a successful run. Only globally routable IP addresses are eligible for TCP and Xray checks. Only Germany and Turkey are allowed. Xray latency is measured from the GitHub runner through the proxy; it is not a user's local ping. Unsupported URI formats are reported separately and are not automatically declared dead. This initial implementation does not include Check-host's Iran-node test; do not interpret runner checks as VLESS handshakes from Iran.
