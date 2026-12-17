"""Tiles computed from the cluster's Prometheus and Alertmanager (kube-prometheus-stack).

Everything cluster-side is read from metrics, so the dock needs no Kubernetes RBAC at all.
"""
from __future__ import annotations

import time

from ..config import Config
from ..http import get_json, qs
from ..tiles import BAD, IDLE, OK, WARN, NotConfigured, Tile, ago, pct, until


class Prom:
    def __init__(self, cfg: Config):
        self.url = cfg.prometheus_url

    def q(self, expr: str) -> list[dict]:
        if not self.url:
            raise NotConfigured("PROMETHEUS_URL")
        data = get_json(qs(self.url + "/api/v1/query", query=expr))
        if data.get("status") != "success":
            raise RuntimeError(data.get("error", "query failed"))
        return data["data"]["result"]

    def by(self, expr: str, label: str) -> dict[str, float]:
        return {r["metric"].get(label, ""): float(r["value"][1]) for r in self.q(expr)}

    def one(self, expr: str, default: float | None = None) -> float | None:
        r = self.q(expr)
        return float(r[0]["value"][1]) if r else default


NODE = '* on(instance) group_left(nodename) node_uname_info'


def servers(cfg: Config) -> Tile:
    p = Prom(cfg)
    up = p.by(f'up{{job="node-exporter"}} {NODE}', "nodename")
    cpu = p.by(f'(1 - avg by (instance) (rate(node_cpu_seconds_total{{mode="idle"}}[5m]))) {NODE}', "nodename")
    mem = p.by(f'(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) {NODE}', "nodename")
    disk = p.by(f'(1 - node_filesystem_avail_bytes{{mountpoint="/"}} / node_filesystem_size_bytes{{mountpoint="/"}}) {NODE}',
                "nodename")
    boot = p.by(f'(time() - node_boot_time_seconds) {NODE}', "nodename")
    down = [n for n, v in up.items() if v < 1]
    hot = [n for n in up if cpu.get(n, 0) > .85 or mem.get(n, 0) > .9 or disk.get(n, 0) > .85]
    lines = [f"{_short(n)}  {pct(cpu.get(n, 0))} cpu · {pct(mem.get(n, 0))} mem"
             + (f" · {pct(disk.get(n, 0))} disk" if disk.get(n, 0) > .7 else "") for n in sorted(up)]
    if boot and len(lines) < 4:
        newest = min(boot, key=boot.get)
        lines.append(f"last reboot: {_short(newest)} {until(boot[newest])} ago")
    status = BAD if down else WARN if hot else OK
    return Tile(status=status, value=f"{len(up) - len(down)}/{len(up)} up", detail=lines)


def kubernetes(cfg: Config) -> Tile:
    p = Prom(cfg)
    ready = p.by('kube_node_status_condition{condition="Ready",status="true"}', "node")
    bad_pods = p.one('sum(kube_pod_status_phase{phase=~"Pending|Failed|Unknown"} > 0)', 0) or 0
    crash = p.one('count(kube_pod_container_status_waiting_reason{reason=~"CrashLoopBackOff|ImagePullBackOff|ErrImagePull"} > 0)', 0) or 0
    apps = p.q('argocd_app_info')
    unhealthy = [a["metric"].get("name") for a in apps if a["metric"].get("health_status") not in ("Healthy",)]
    outofsync = [a["metric"].get("name") for a in apps if a["metric"].get("sync_status") not in ("Synced",)]
    alerts = _alerts(cfg, p)
    nodes_ok = sum(1 for v in ready.values() if v >= 1)
    detail = [f"{nodes_ok}/{len(ready)} nodes · {int(bad_pods + crash)} stuck pods"]
    if apps:
        detail.append(f"argo {len(apps) - len(unhealthy)}/{len(apps)} healthy")
    if outofsync:
        detail.append("out of sync: " + ", ".join(sorted(outofsync)[:3]))
    if unhealthy:
        detail.append("unhealthy: " + ", ".join(sorted(unhealthy)[:4]))
    if alerts:
        detail.append("alerts: " + ", ".join(alerts[:3]))
    status = BAD if nodes_ok < len(ready) or unhealthy else WARN if (bad_pods or crash or alerts or outofsync) else OK
    value = "all green" if status == OK else f"{len(alerts)} alert{'s' * (len(alerts) != 1)}" if alerts else "attention"
    return Tile(status=status, value=value, detail=detail[:4])


def _alerts(cfg: Config, p: Prom) -> list[str]:
    quiet = {"Watchdog", "InfoInhibitor"}
    names = {r["metric"].get("alertname", "?") for r in p.q('ALERTS{alertstate="firing",severity!="none"}')}
    return sorted(names - quiet)


def pipeline(cfg: Config) -> Tile:
    p = Prom(cfg)
    ns = 'namespace="content-pipeline"'
    deps = p.by(f'kube_deployment_status_replicas_available{{{ns}}}', "deployment")
    want = p.by(f'kube_deployment_spec_replicas{{{ns}}}', "deployment")
    last_ok = p.by(f'kube_cronjob_status_last_successful_time{{{ns}}}', "cronjob")
    last_sched = p.by(f'kube_cronjob_status_last_schedule_time{{{ns}}}', "cronjob")
    failed = p.one(f'count(kube_job_status_failed{{{ns}}} > 0 and on(job_name) '
                   f'(time() - kube_job_status_start_time{{{ns}}} < 86400))', 0) or 0
    used = p.one(f'sum(kubelet_volume_stats_used_bytes{{{ns}}})')
    cap = p.one(f'sum(kubelet_volume_stats_capacity_bytes{{{ns}}})')
    now = time.time()
    down = [d for d, w in want.items() if w > 0 and deps.get(d, 0) < w]
    detail = []
    for cj in sorted(last_sched):
        ok_t = last_ok.get(cj)
        detail.append(f"{cj.replace('content-', '')}: last ok {ago(now - ok_t) if ok_t else 'never'}")
    if failed:
        detail.append(f"{int(failed)} failed run(s) in 24h")
    progress = used / cap if used and cap else None
    if progress is not None:
        detail.append(f"disk {used / 2**30:.1f} / {cap / 2**30:.0f} GiB")
    status = BAD if down else WARN if failed or (progress or 0) > .85 else OK
    value = f"{', '.join(down)} down" if down else "running" if deps else "no workloads"
    return Tile(status=status if deps else IDLE, value=value, detail=detail[:4], progress=progress)


def storage(cfg: Config) -> Tile:
    p = Prom(cfg)
    used = p.by('longhorn_node_storage_usage_bytes', "node")
    cap = p.by('longhorn_node_storage_capacity_bytes', "node")
    vols_bad = p.one('count(longhorn_volume_robustness == 2 or longhorn_volume_robustness == 3)', 0) or 0
    lines = [f"{_short(n)}  {used.get(n, 0) / 2**30:.0f} / {c / 2**30:.0f} GiB" for n, c in sorted(cap.items()) if c]
    total_u, total_c = sum(used.values()), sum(cap.values()) or 1
    frac = total_u / total_c
    if vols_bad:
        lines.append(f"{int(vols_bad)} volume(s) degraded or faulted")
    status = BAD if frac > .9 else WARN if frac > .8 or vols_bad else OK
    return Tile(status=status, value=f"{(total_c - total_u) / 2**40:.2f} TiB free", detail=lines, progress=frac)


def gpu(cfg: Config) -> Tile:
    p = Prom(cfg)
    util = p.one('max(DCGM_FI_DEV_GPU_UTIL)')
    if util is None:
        return Tile(status=IDLE, value="no metrics", detail=["DCGM exporter not scraped"])
    temp = p.one('max(DCGM_FI_DEV_GPU_TEMP)', 0)
    mem = p.one('max(DCGM_FI_DEV_FB_USED)', 0)
    pods = [r["metric"].get("exported_pod") or r["metric"].get("pod", "") for r in
            p.q('DCGM_FI_DEV_GPU_UTIL{exported_pod!=""}')]
    detail = [f"{temp:.0f}°C · {mem / 1024:.1f} GiB VRAM"]
    if pods:
        detail.append("used by " + ", ".join(sorted(set(pods))[:2]))
    status = WARN if temp and temp > 83 else OK
    return Tile(status=status, value="idle" if util < 3 else f"{util:.0f}% busy", detail=detail, progress=util / 100)


def _short(node: str) -> str:
    return node.replace("k3s-", "")
