#!/usr/bin/env python3
"""Independent Xray chained-proxy checks for every unique collected config.

The relay URI is read only from XRAY_RELAY_URI (GitHub Actions Secret).
The primary collector and its subscriptions are never modified.
"""
import base64
import concurrent.futures
import copy
import ipaddress
import json
import os
import shutil
import socket
import statistics
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import collector

OUT = Path("sub")
SOURCE = OUT / "all-unique-plain.txt"
RELAY_TESTS = int(os.getenv("RELAY_XRAY_TESTS", "5"))
RELAY_MIN_OK = int(os.getenv("RELAY_MIN_SUCCESSES", "2"))
RELAY_WORKERS = int(os.getenv("RELAY_WORKERS", "16"))
RELAY_TIMEOUT = float(os.getenv("RELAY_XRAY_TIMEOUT", "5"))
TEST_URL = "https://www.instagram.com/"
ACCEPTED_HTTP = {"200", "204", "301", "302"}
XRAY = shutil.which("xray")
CURL = shutil.which("curl")


def public_ip_for_host(host):
    """Resolve a host and return a globally routable address, or None."""
    try:
        ip = ipaddress.ip_address(host)
        return str(ip) if collector.is_public_ip(str(ip)) else None
    except ValueError:
        pass
    try:
        rows = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return None
    for row in rows:
        candidate = row[4][0]
        if collector.is_public_ip(candidate):
            return candidate
    return None


def with_resolved_address(node):
    """Copy an outbound and pin its server address to a vetted public IP.

    Parsed TLS/Reality SNI and transport host fields are preserved.
    """
    ip = public_ip_for_host(node["host"])
    if not ip:
        return None
    result = copy.deepcopy(node)
    result["ip"] = ip
    result["outbound"]["settings"]["address"] = ip
    return result


def make_chained_outbounds(target_outbound, relay_outbound):
    """Route the target node's underlying connection through the relay."""
    target = copy.deepcopy(target_outbound)
    relay = copy.deepcopy(relay_outbound)
    target["tag"] = "relay-check-target"
    relay["tag"] = "relay-check-upstream"

    stream = target.setdefault("streamSettings", {})
    sockopt = stream.setdefault("sockopt", {})
    sockopt["dialerProxy"] = "relay-check-upstream"

    # The relay must connect directly; never let it chain back into itself.
    relay_stream = relay.setdefault("streamSettings", {})
    relay_sockopt = relay_stream.setdefault("sockopt", {})
    relay_sockopt.pop("dialerProxy", None)

    return [
        target,
        relay,
        {"protocol": "freedom", "tag": "direct", "settings": {}},
    ]


def build_xray_config(outbounds, socks_port):
    return {
        "log": {"loglevel": "warning"},
        "inbounds": [{
            "listen": "127.0.0.1",
            "port": socks_port,
            "protocol": "socks",
            "settings": {"auth": "noauth", "udp": False},
        }],
        "outbounds": outbounds,
    }


def evaluate_acceptance(results, minimum=RELAY_MIN_OK):
    return sum(1 for item in results if item.get("ok")) >= minimum


def probe_outbounds(outbounds, attempts, timeout=RELAY_TIMEOUT):
    """Start Xray once, then perform repeated HTTPS probes through local SOCKS."""
    if not XRAY or not CURL:
        return [{
            "attempt": i,
            "ok": False,
            "error": "xray_or_curl_missing",
            "elapsed_ms": None,
            "http_status": None,
        } for i in range(1, attempts + 1)]

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        socks_port = sock.getsockname()[1]

    config = build_xray_config(outbounds, socks_port)
    results = []
    with tempfile.TemporaryDirectory(prefix="relay-xray-") as directory:
        config_path = Path(directory) / "config.json"
        log_path = Path(directory) / "xray.log"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        config_path.chmod(0o600)
        process = None
        try:
            with log_path.open("w+", encoding="utf-8") as log:
                process = subprocess.Popen(
                    [XRAY, "run", "-c", str(config_path)],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
                ready = False
                deadline = time.time() + 3
                while time.time() < deadline and process.poll() is None:
                    try:
                        with socket.create_connection(
                            ("127.0.0.1", socks_port), timeout=0.15
                        ):
                            ready = True
                            break
                    except OSError:
                        time.sleep(0.08)

                if not ready:
                    return [{
                        "attempt": i,
                        "ok": False,
                        "error": "xray_listener_not_ready",
                        "elapsed_ms": None,
                        "http_status": None,
                    } for i in range(1, attempts + 1)]

                for attempt in range(1, attempts + 1):
                    started = time.perf_counter()
                    try:
                        response = subprocess.run(
                            [
                                CURL, "-sS", "-L", "-o", "/dev/null",
                                "-w", "%{http_code}",
                                "--connect-timeout", "4",
                                "--max-time", str(timeout),
                                "--socks5-hostname",
                                f"127.0.0.1:{socks_port}",
                                TEST_URL,
                            ],
                            capture_output=True,
                            text=True,
                            timeout=timeout + 2,
                        )
                        status = response.stdout.strip()
                        ok = response.returncode == 0 and status in ACCEPTED_HTTP
                        results.append({
                            "attempt": attempt,
                            "ok": ok,
                            "http_status": status or None,
                            "elapsed_ms": round(
                                (time.perf_counter() - started) * 1000, 2
                            ),
                            "curl_exit_code": response.returncode,
                            "error": response.stderr.strip()[:300] if response.returncode else None,
                        })
                    except Exception as exc:
                        results.append({
                            "attempt": attempt,
                            "ok": False,
                            "http_status": None,
                            "elapsed_ms": round(
                                (time.perf_counter() - started) * 1000, 2
                            ),
                            "error": type(exc).__name__,
                        })
        finally:
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
    return results


def load_unique_nodes():
    if not SOURCE.is_file():
        raise FileNotFoundError("sub/all-unique-plain.txt is missing; run the main collector first.")
    nodes = []
    invalid = []
    seen = set()
    for line_number, line in enumerate(SOURCE.read_text(encoding="utf-8").splitlines(), 1):
        uri = collector.clean_uri(line)
        if not uri:
            continue
        try:
            node = collector.parse(uri)
        except Exception as exc:
            invalid.append({"line": line_number, "error": type(exc).__name__})
            continue
        if node["id"] not in seen:
            seen.add(node["id"])
            nodes.append(node)
    return nodes, invalid


def write_report(report):
    OUT.mkdir(exist_ok=True)
    (OUT / "relay-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def write_subscription(nodes):
    # Base64 and plain outputs are deliberately separate from mix-all.txt.
    links = [node["uri"] for node in nodes]
    plain = "\n".join(links) + ("\n" if links else "")
    (OUT / "relay-checked-plain.txt").write_text(plain, encoding="utf-8")
    (OUT / "relay-checked.txt").write_text(
        base64.b64encode(plain.encode()).decode(), encoding="ascii"
    )


def run():
    started = time.time()
    OUT.mkdir(exist_ok=True)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "independent_xray_chain_via_secret_relay",
        "source": str(SOURCE),
        "test_target": TEST_URL,
        "policy": {
            "attempts": RELAY_TESTS,
            "minimum_successes": RELAY_MIN_OK,
            "workers": RELAY_WORKERS,
            "timeout_seconds": RELAY_TIMEOUT,
            "country_filter": None,
        },
        "relay_status": "not_checked",
        "previous_subscription_preserved": True,
    }

    relay_uri = os.getenv("XRAY_RELAY_URI", "").strip()
    if not relay_uri:
        report.update(
            relay_status="missing_secret",
            error="Add the relay URI as the XRAY_RELAY_URI GitHub Actions Secret.",
            duration_seconds=round(time.time() - started, 2),
        )
        write_report(report)
        return 2
    if not XRAY or not CURL:
        report.update(
            relay_status="runner_dependency_missing",
            error="Xray or curl is not installed on the runner.",
            duration_seconds=round(time.time() - started, 2),
        )
        write_report(report)
        return 2

    try:
        relay_node = collector.parse(relay_uri)
        relay_node = with_resolved_address(relay_node)
        if not relay_node:
            raise ValueError("relay host did not resolve to a public IP")
    except Exception:
        report.update(
            relay_status="invalid_relay_secret",
            error="The relay secret is not a valid supported VLESS/Shadowsocks URI with a public endpoint.",
            duration_seconds=round(time.time() - started, 2),
        )
        write_report(report)
        return 2

    # Separate TCP reachability from Xray/TLS negotiation so the report
    # distinguishes a blocked endpoint from a protocol/configuration failure.
    try:
        with socket.create_connection(
            (relay_node["ip"], relay_node["port"]), timeout=5
        ):
            report["relay_tcp_preflight"] = {"ok": True}
    except OSError as exc:
        report.update(
            relay_status="unavailable",
            relay_tcp_preflight={"ok": False, "error": type(exc).__name__},
            error="Relay TCP endpoint is not reachable from the GitHub runner.",
            duration_seconds=round(time.time() - started, 2),
        )
        write_report(report)
        return 2

    relay_outbound = copy.deepcopy(relay_node["outbound"])
    relay_outbound["tag"] = "relay-check-upstream"
    relay_preflight = probe_outbounds(
        [relay_outbound, {"protocol": "freedom", "tag": "direct", "settings": {}}],
        attempts=2,
    )
    report["relay_preflight"] = relay_preflight
    if not any(item["ok"] for item in relay_preflight):
        report.update(
            relay_status="unavailable",
            error="Relay preflight failed; no target configs were marked as rejected.",
            duration_seconds=round(time.time() - started, 2),
        )
        write_report(report)
        return 2

    report["relay_status"] = "available"
    try:
        nodes, invalid = load_unique_nodes()
    except Exception as exc:
        report.update(
            source_status="unavailable",
            error=type(exc).__name__,
            duration_seconds=round(time.time() - started, 2),
        )
        write_report(report)
        return 2

    # Exclude the relay itself to avoid a self-referential chain.
    nodes = [node for node in nodes if node["id"] != relay_node["id"]]
    report["input_unique_configs"] = len(nodes)
    report["invalid_configs"] = invalid

    resolved = []
    rejected_private = 0
    for node in nodes:
        safe_node = with_resolved_address(node)
        if safe_node:
            resolved.append(safe_node)
        else:
            rejected_private += 1

    report["public_endpoints_eligible"] = len(resolved)
    report["non_public_or_unresolved_skipped"] = rejected_private

    def check_one(node):
        outbounds = make_chained_outbounds(node["outbound"], relay_outbound)
        checks = probe_outbounds(outbounds, RELAY_TESTS)
        successful = [
            item["elapsed_ms"] for item in checks
            if item["ok"] and item.get("elapsed_ms") is not None
        ]
        return {
            "node": node,
            "tests": checks,
            "successes": len(successful),
            "accepted": evaluate_acceptance(checks),
            "avg_success_ms": round(statistics.mean(successful), 2) if successful else None,
            "median_success_ms": round(statistics.median(successful), 2) if successful else None,
        }

    results = []
    with concurrent.futures.ThreadPoolExecutor(
        max_workers=max(1, RELAY_WORKERS)
    ) as pool:
        futures = [pool.submit(check_one, node) for node in resolved]
        for future in concurrent.futures.as_completed(futures):
            try:
                results.append(future.result())
            except Exception as exc:
                results.append({
                    "node": None,
                    "tests": [],
                    "successes": 0,
                    "accepted": False,
                    "avg_success_ms": None,
                    "median_success_ms": None,
                    "error": type(exc).__name__,
                })

    accepted = [item for item in results if item["accepted"] and item["node"]]
    accepted.sort(key=lambda item: (
        -item["successes"],
        item["median_success_ms"] if item["median_success_ms"] is not None else float("inf"),
        item["node"]["protocol"],
        item["node"]["host"],
        item["node"]["port"],
    ))
    accepted_nodes = [item["node"] for item in accepted]

    # Never erase a previously published relay list because a transient outage
    # or a zero-result run would otherwise look like a successful empty update.
    if accepted_nodes:
        write_subscription(accepted_nodes)
        report["previous_subscription_preserved"] = False

    report["results"] = [
        {
            "id": item["node"]["id"],
            "protocol": item["node"]["protocol"],
            "host": item["node"]["host"],
            "port": item["node"]["port"],
            "successes": item["successes"],
            "attempts": len(item["tests"]),
            "success_rate_percent": round(item["successes"] / RELAY_TESTS * 100, 1),
            "avg_success_ms": item["avg_success_ms"],
            "median_success_ms": item["median_success_ms"],
            "accepted": item["accepted"],
            "tests": item["tests"],
            "error": item.get("error"),
        }
        for item in results if item.get("node")
    ]
    report["totals"] = {
        "input_unique_configs": len(nodes),
        "eligible_public_endpoints": len(resolved),
        "tested": len(results),
        "accepted": len(accepted_nodes),
        "rejected": sum(1 for item in results if item.get("node") and not item["accepted"]),
        "vless": sum(1 for node in accepted_nodes if node["protocol"] == "vless"),
        "ss": sum(1 for node in accepted_nodes if node["protocol"] == "ss"),
    }
    report["duration_seconds"] = round(time.time() - started, 2)
    write_report(report)
    print(json.dumps(report["totals"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
