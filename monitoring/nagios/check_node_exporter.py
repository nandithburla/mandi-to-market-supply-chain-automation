#!/usr/bin/env python3
# =====================================================================================================
# monitoring/nagios/check_node_exporter.py: Nagios plugin that reads REAL CPU/memory/disk of a server
# -----------------------------------------------------------------------------------------------------
# WHAT: downloads http://<host>:9100/metrics from node-exporter and compares one value with the warning
#       and critical thresholds:
#         --metric cpu     load average (1 min) per CPU core, in %   (100% = every core fully busy)
#         --metric memory  used memory in %                            (MemTotal - MemAvailable)
#         --metric disk    used space of the root filesystem "/" in %
# WHY:  EKS worker nodes are managed by AWS, so we do not install a Nagios agent (NRPE) on them (D6).
#       node-exporter already runs on every node (Prometheus stack), so Nagios reuses it. The Nagios
#       server runs node-exporter too, so all hosts are checked the same way.
# HOW:  Ansible installs this file as /usr/local/lib/nagios/plugins/check_node_exporter; commands.cfg
#       defines "mandi_check_node_exporter". Nagios reads the exit code:
#       0 = OK, 1 = WARNING, 2 = CRITICAL, 3 = UNKNOWN (e.g. exporter unreachable), plus one line of text
#       and performance data after the "|" (Nagios can graph it).
# Example: check_node_exporter --host 10.20.10.15 --metric memory --warning 80 --critical 90
# Standard library only, so nothing extra must be installed.
# =====================================================================================================
import argparse
import re
import sys
import urllib.request

OK, WARNING, CRITICAL, UNKNOWN = 0, 1, 2, 3
STATUS_TEXT = {OK: "OK", WARNING: "WARNING", CRITICAL: "CRITICAL", UNKNOWN: "UNKNOWN"}


def fetch_metrics(host: str, port: int, timeout: float) -> str:
    with urllib.request.urlopen(f"http://{host}:{port}/metrics", timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def values(metrics: str, name: str, label_filter: str = "") -> list[float]:
    """All sample values of one metric whose label set contains label_filter (e.g. 'mountpoint="/"')."""
    pattern = re.compile(rf"^{re.escape(name)}(\{{[^}}]*\}})?\s+([0-9.eE+-]+)$", re.MULTILINE)
    found = []
    for labels, value in pattern.findall(metrics):
        if label_filter in (labels or ""):
            found.append(float(value))
    return found


def measure(metrics: str, metric: str) -> tuple[float, str]:
    """Returns (percentage, human-readable detail)."""
    if metric == "cpu":
        cores = len(values(metrics, "node_cpu_seconds_total", 'mode="idle"'))
        load1 = values(metrics, "node_load1")[0]
        return 100.0 * load1 / cores, f"load1={load1:.2f} on {cores} cores"
    if metric == "memory":
        total = values(metrics, "node_memory_MemTotal_bytes")[0]
        available = values(metrics, "node_memory_MemAvailable_bytes")[0]
        return 100.0 * (total - available) / total, f"{(total - available) / 2**20:.0f} MiB of {total / 2**20:.0f} MiB used"
    if metric == "disk":
        size = values(metrics, "node_filesystem_size_bytes", 'mountpoint="/"')[0]
        avail = values(metrics, "node_filesystem_avail_bytes", 'mountpoint="/"')[0]
        return 100.0 * (size - avail) / size, f"{(size - avail) / 2**30:.1f} GiB of {size / 2**30:.1f} GiB used on /"
    raise ValueError(metric)


def main() -> int:
    parser = argparse.ArgumentParser(description="Nagios check based on node-exporter metrics")
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=9100)
    parser.add_argument("--metric", required=True, choices=["cpu", "memory", "disk"])
    parser.add_argument("--warning", type=float, required=True, help="warning threshold in percent")
    parser.add_argument("--critical", type=float, required=True, help="critical threshold in percent")
    parser.add_argument("--timeout", type=float, default=8.0)
    args = parser.parse_args()

    try:
        percent, detail = measure(fetch_metrics(args.host, args.port, args.timeout), args.metric)
    except Exception as error:  # unreachable exporter, timeout, missing metric => UNKNOWN, never a fake OK
        print(f"{args.metric.upper()} UNKNOWN - cannot read node-exporter on {args.host}:{args.port}: {error}")
        return UNKNOWN

    status = CRITICAL if percent >= args.critical else WARNING if percent >= args.warning else OK
    print(f"{args.metric.upper()} {STATUS_TEXT[status]} - {percent:.1f}% ({detail}) "
          f"| {args.metric}_percent={percent:.1f}%;{args.warning:g};{args.critical:g};0;100")
    return status


if __name__ == "__main__":
    sys.exit(main())
