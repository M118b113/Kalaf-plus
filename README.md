# ConfigsHUB-VLESS

A subscription collector for VLESS and VMess. Sources: PersianVPNHub Telegram preview and the three configured public raw subscriptions. Only nodes geolocated to Germany (DE) or Turkey (TR) are considered.

## Checks
1. TCP connect (4s timeout, 100 workers).
2. Up to five real Xray proxy checks against https://www.gstatic.com/generate_204 (8s each). A node is accepted only with at least 3 successful checks.
3. `vless-under-300ms.txt` contains accepted VLESS nodes whose mean successful end-to-end runner check is strictly below 300ms.

Remarks are replaced with country flags. Subscription files are Base64; matching `*-plain.txt` files are plain URI lists. `sub/report.json` records per-node TCP/Xray timings, HTTP statuses, errors, country, and acceptance reason.

## Run
Requires Python 3.11+, Xray-core and curl on PATH:
```sh
python -m pip install -r requirements.txt
python collector.py
```

GitHub Actions runs every six hours at 00:00, 06:00, 12:00 and 18:00 UTC, and supports manual dispatch.

## Notes
Country is inferred from server IP geolocation and can be inaccurate. Only Germany and Turkey are allowed. Xray latency is measured from the GitHub runner through the proxy; it is not a user's local ping. Unsupported URI formats are reported separately and are not automatically declared dead. This initial implementation does not include Check-host's Iran-node test; do not interpret runner checks as VLESS handshakes from Iran.
