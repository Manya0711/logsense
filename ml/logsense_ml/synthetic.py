"""Seeded generator for a realistic, labelled microservice log dataset.

Design goals (so the evaluation is meaningful, not trivially separable):
* Normal traffic follows a daily cycle across 8 services.
* Normal data contains *benign* errors (declined payments, unregistered push
  tokens), occasional failed logins, slow queries, and *normal bursts*
  (nightly inventory sync, morning email campaign, nightly backup, daily deploy).
  So neither "level == ERROR" nor "burst of lines" alone identifies anomalies.
* Anomalies are injected incidents, each line labelled with its type:
  db_pool_exhaustion, auth_bruteforce, http_500_spike, timeout_cascade,
  oom_restart_loop, latency_spike, rare_message, off_hours_admin.
"""

from __future__ import annotations

import csv
import math
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

START = datetime(2024, 5, 6, tzinfo=timezone.utc)  # a Monday
DAYS = 7


@dataclass(slots=True)
class SyntheticEvent:
    timestamp: datetime
    level: str
    service: str
    message: str
    is_anomaly: bool = False
    anomaly_type: str = ""

    def to_line(self) -> str:
        ts = self.timestamp.strftime("%Y-%m-%d %H:%M:%S.") + f"{self.timestamp.microsecond // 1000:03d}"
        return f"{ts} {self.level} [{self.service}] {self.message}"


class _Gen:
    """Random helpers bound to one seeded RNG."""

    def __init__(self, seed: int) -> None:
        self.rng = np.random.default_rng(seed)

    def choice(self, items: list[str]) -> str:
        return items[int(self.rng.integers(len(items)))]

    def int(self, lo: int, hi: int) -> int:
        return int(self.rng.integers(lo, hi + 1))

    def latency(self, median: float, sigma: float = 0.45) -> int:
        return max(1, int(self.rng.lognormal(math.log(median), sigma)))

    def uuid(self) -> str:
        return str(uuid.UUID(bytes=self.rng.bytes(16), version=4))

    def user(self) -> str:
        return f"u{self.int(1000, 9999)}"

    def ip(self) -> str:
        return f"10.{self.int(0, 3)}.{self.int(0, 255)}.{self.int(1, 254)}"


Template = Callable[[_Gen], tuple[str, str]]  # returns (level, message)

RESOURCES = ["orders", "products", "users", "cart", "inventory"]

NORMAL_TEMPLATES: dict[str, list[tuple[float, Template]]] = {
    "api-gateway": [
        (45, lambda g: ("INFO", f"GET /api/v1/{g.choice(RESOURCES)}/{g.int(1, 99999)} status=200 took {g.latency(80)}ms")),
        (12, lambda g: ("INFO", f"POST /api/v1/orders status=201 took {g.latency(140)}ms")),
        (6, lambda g: ("WARNING", f"GET /api/v1/products/{g.int(1, 99999)} status=404 took {g.latency(30)}ms")),
        (5, lambda g: ("INFO", "Health check passed")),
        (1.5, lambda g: ("WARNING", f"Rate limit approaching for client c{g.int(10, 99)} ({g.int(800, 990)}/1000 rpm)")),
        (0.6, lambda g: ("ERROR", f"POST /api/v1/cart status=502 took {g.latency(900)}ms upstream reset")),
    ],
    "auth-service": [
        (40, lambda g: ("INFO", f"User {g.user()} logged in from {g.ip()}")),
        (25, lambda g: ("INFO", f"Token refreshed for user {g.user()}")),
        (4, lambda g: ("WARNING", f"Login failed for user={g.user()} from {g.ip()}: invalid password")),
        (8, lambda g: ("INFO", f"Session expired for user {g.user()}")),
    ],
    "payment-service": [
        (40, lambda g: ("INFO", f"Payment {g.uuid()} authorized amount={g.int(5, 900)}.{g.int(0, 99):02d} currency=USD")),
        (6, lambda g: ("ERROR", f"Payment {g.uuid()} declined by issuer: insufficient funds")),
        (5, lambda g: ("INFO", f"Refund {g.uuid()} processed")),
        (15, lambda g: ("DEBUG", f"Fraud score {g.int(1, 60)} for payment {g.uuid()}")),
        (2, lambda g: ("WARNING", f"Bank gateway responded slowly took {g.latency(2200, 0.3)}ms")),
    ],
    "order-service": [
        (35, lambda g: ("INFO", f"Order {g.int(100000, 999999)} created for user {g.user()} items={g.int(1, 8)}")),
        (20, lambda g: ("INFO", f"Order {g.int(100000, 999999)} status changed to {g.choice(['PAID', 'SHIPPED', 'DELIVERED'])}")),
        (25, lambda g: ("DEBUG", f"Cache hit for order:{g.int(100000, 999999)}")),
        (3, lambda g: ("WARNING", f"Inventory low for sku SKU-{g.int(1000, 9999)} (qty={g.int(0, 5)})")),
    ],
    "inventory-service": [
        (30, lambda g: ("INFO", f"Stock updated sku=SKU-{g.int(1000, 9999)} qty={g.int(0, 500)}")),
        (10, lambda g: ("DEBUG", f"Sync batch {g.int(1, 400)} completed in {g.latency(300)}ms")),
        (3, lambda g: ("WARNING", f"Slow query on inventory_items took {g.latency(900, 0.25)}ms")),
    ],
    "user-service": [
        (30, lambda g: ("INFO", f"Profile updated for user {g.user()}")),
        (10, lambda g: ("INFO", f"New user registered {g.user()}")),
        (10, lambda g: ("DEBUG", f"Avatar resized in {g.latency(45)}ms")),
    ],
    "notification-service": [
        (35, lambda g: ("INFO", f"Email sent to user {g.user()} template=order_confirmation")),
        (4, lambda g: ("WARNING", f"SMTP retry {g.int(1, 3)}/3 for message {g.uuid()}")),
        (4, lambda g: ("ERROR", f"Push notification failed for device {g.rng.bytes(8).hex()}: token not registered")),
    ],
    "db-proxy": [
        (30, lambda g: ("DEBUG", f"Connection pool stats active={g.int(3, 30)}/50 idle={g.int(5, 40)}")),
        (30, lambda g: ("INFO", f"Query executed in {g.latency(12)}ms")),
        (3, lambda g: ("WARNING", f"Slow query detected took {g.latency(1100, 0.3)}ms")),
    ],
}

SERVICE_WEIGHTS = {
    "api-gateway": 30, "auth-service": 12, "payment-service": 10, "order-service": 14,
    "inventory-service": 8, "user-service": 8, "notification-service": 8, "db-proxy": 10,
}


def _daily_intensity(ts: datetime) -> float:
    """Relative traffic: low at night (~0.15), peak mid-afternoon (1.0)."""
    hour = ts.hour + ts.minute / 60
    return 0.15 + 0.85 * math.exp(-((hour - 14.5) ** 2) / (2 * 4.0**2))


def _pick_weighted(g: _Gen, weighted: list[tuple[float, Template]]) -> Template:
    weights = np.array([w for w, _ in weighted], dtype=float)
    return weighted[int(g.rng.choice(len(weighted), p=weights / weights.sum()))][1]


def _normal_traffic(g: _Gen, target: int) -> list[SyntheticEvent]:
    """Non-homogeneous Poisson process via thinning, ~`target` events over DAYS."""
    total_seconds = DAYS * 86400
    peak_rate = target / (total_seconds * 0.55)  # 0.55 ≈ mean of _daily_intensity
    services = list(SERVICE_WEIGHTS)
    svc_p = np.array([SERVICE_WEIGHTS[s] for s in services], dtype=float)
    svc_p /= svc_p.sum()

    events: list[SyntheticEvent] = []
    t = 0.0
    while True:
        t += float(g.rng.exponential(1 / peak_rate))
        if t >= total_seconds:
            break
        ts = START + timedelta(seconds=t)
        if g.rng.random() > _daily_intensity(ts):
            continue
        service = services[int(g.rng.choice(len(services), p=svc_p))]
        level, message = _pick_weighted(g, NORMAL_TEMPLATES[service])(g)
        events.append(SyntheticEvent(ts, level, service, message))
    return events


def _burst(g: _Gen, at: datetime, n: int, seconds: float, make: Callable[[], tuple[str, str, str]],
           anomaly_type: str = "") -> list[SyntheticEvent]:
    out = []
    for _ in range(n):
        level, service, message = make()
        ts = at + timedelta(seconds=float(g.rng.uniform(0, seconds)))
        out.append(SyntheticEvent(ts, level, service, message, bool(anomaly_type), anomaly_type))
    return out


def _scheduled_normal_bursts(g: _Gen) -> list[SyntheticEvent]:
    """Legitimate periodic activity that is bursty or happens at night."""
    events: list[SyntheticEvent] = []
    for day in range(DAYS):
        base = START + timedelta(days=day)
        # Nightly inventory sync: 40-70 stock updates in ~3 minutes at 01:30.
        events += _burst(g, base + timedelta(hours=1, minutes=30), g.int(40, 70), 180, lambda: (
            "INFO", "inventory-service", f"Stock updated sku=SKU-{g.int(1000, 9999)} qty={g.int(0, 500)}"))
        # Nightly backup at 02:00.
        events.append(SyntheticEvent(base + timedelta(hours=2), "INFO", "db-proxy", "Nightly backup job started"))
        events.append(SyntheticEvent(base + timedelta(hours=2, minutes=g.int(9, 14)), "INFO", "db-proxy",
                                     f"Nightly backup job completed in {g.int(500, 800)}s"))
        # Morning email campaign: 50-90 emails in ~4 minutes at 09:00.
        events += _burst(g, base + timedelta(hours=9), g.int(50, 90), 240, lambda: (
            "INFO", "notification-service", f"Email sent to user {g.user()} template=weekly_digest"))
        # Daily deploy at ~11:00: each service restarts once.
        for svc in ("order-service", "payment-service"):
            events.append(SyntheticEvent(base + timedelta(hours=11, seconds=g.int(0, 600)), "INFO", svc,
                                         f"Service {svc} starting (pid={g.int(1000, 65000)}, version=2.4.{day})"))
    return events


# --------------------------------------------------------------------------- #
# Incidents
# --------------------------------------------------------------------------- #
def _db_pool_exhaustion(g: _Gen, at: datetime) -> list[SyntheticEvent]:
    t = "db_pool_exhaustion"
    return _burst(g, at, g.int(12, 22), 120, lambda: (
        "ERROR", "db-proxy", f"Connection pool exhausted active=50/50, request waited {g.int(5000, 30000)}ms"), t) + \
        _burst(g, at + timedelta(seconds=10), g.int(8, 14), 120, lambda: (
            "ERROR", "order-service", "could not connect to database: connection pool timeout after 30000ms"), t)


def _auth_bruteforce(g: _Gen, at: datetime) -> list[SyntheticEvent]:
    ip = g.ip()
    # Same template as normal failed logins: only the rate gives it away.
    return _burst(g, at, g.int(25, 45), 100, lambda: (
        "WARNING", "auth-service", f"Login failed for user=admin from {ip}: invalid password"), "auth_bruteforce")


def _http_500_spike(g: _Gen, at: datetime) -> list[SyntheticEvent]:
    return _burst(g, at, g.int(14, 26), 90, lambda: (
        "ERROR", "api-gateway", f"POST /api/v1/checkout status=500 took {g.latency(250)}ms Internal Server Error"),
        "http_500_spike")


def _timeout_cascade(g: _Gen, at: datetime) -> list[SyntheticEvent]:
    t = "timeout_cascade"
    return _burst(g, at, g.int(8, 14), 150, lambda: (
        "ERROR", "payment-service", "Upstream call to bank-gateway timed out after 30000ms"), t) + \
        _burst(g, at + timedelta(seconds=5), g.int(4, 8), 150, lambda: (
            "ERROR", "api-gateway", f"POST /api/v1/payments status=504 took {g.int(30000, 30500)}ms gateway timeout"), t)


def _oom_restart_loop(g: _Gen, at: datetime) -> list[SyntheticEvent]:
    events = []
    for k in range(g.int(3, 5)):
        base = at + timedelta(seconds=45 * k)
        events.append(SyntheticEvent(base, "CRITICAL", "order-service",
                                     "java.lang.OutOfMemoryError: Java heap space", True, "oom_restart_loop"))
        events.append(SyntheticEvent(base + timedelta(seconds=g.int(5, 15)), "INFO", "order-service",
                                     f"Service order-service starting (pid={g.int(1000, 65000)}, version=2.4.3)",
                                     True, "oom_restart_loop"))
    return events


def _latency_spike(g: _Gen, at: datetime) -> list[SyntheticEvent]:
    # INFO level, normal template, only latency is abnormal.
    return _burst(g, at, g.int(10, 18), 120, lambda: (
        "INFO", "api-gateway", f"GET /api/v1/{g.choice(RESOURCES)}/{g.int(1, 99999)} status=200 took {g.int(4000, 12000)}ms"),
        "latency_spike")


RARE_MESSAGES = [
    ("CRITICAL", "order-service", "Segmentation fault at 0x00007f3a in libssl.so.3"),
    ("WARNING", "db-proxy", "Disk /dev/sda1 usage at 98% on data volume"),
    ("WARNING", "api-gateway", "TLS certificate for api.example.com expires in 2 days"),
    ("ERROR", "order-service", "Unexpected NULL in column orders.customer_id for order 551203"),
    ("ERROR", "notification-service", "Kafka consumer group notifications rebalance failed: generation mismatch"),
    ("ERROR", "auth-service", "TLS handshake failed with peer 10.9.9.9: unknown certificate authority"),
    ("WARNING", "payment-service", "Clock skew of 4.2s detected against NTP server"),
    ("ERROR", "inventory-service", "Schema migration 0042 checksum mismatch, refusing to start"),
]


def _rare_message(g: _Gen, at: datetime, idx: int) -> list[SyntheticEvent]:
    level, service, message = RARE_MESSAGES[idx % len(RARE_MESSAGES)]
    return [SyntheticEvent(at, level, service, message, True, "rare_message")]


def _off_hours_admin(g: _Gen, at: datetime) -> list[SyntheticEvent]:
    return [SyntheticEvent(at, "INFO", "user-service",
                           f"Admin {g.user()} exported {g.int(20000, 90000)} customer records to external storage",
                           True, "off_hours_admin")]


def _random_time(g: _Gen, hour_lo: int = 0, hour_hi: int = 23) -> datetime:
    day = g.int(0, DAYS - 1)
    return START + timedelta(days=day, hours=g.int(hour_lo, hour_hi), minutes=g.int(0, 59), seconds=g.int(0, 59))


def _incidents(g: _Gen, scale: float = 1.0) -> list[SyntheticEvent]:
    events: list[SyntheticEvent] = []
    plan: list[tuple[str, int]] = [
        ("db_pool_exhaustion", 5), ("auth_bruteforce", 5), ("http_500_spike", 5), ("timeout_cascade", 5),
        ("oom_restart_loop", 5), ("latency_spike", 6), ("rare_message", 16), ("off_hours_admin", 8),
    ]
    rare_idx = 0
    for kind, count in plan:
        for _ in range(max(1, round(count * scale))):
            if kind == "off_hours_admin":
                events += _off_hours_admin(g, _random_time(g, 0, 4))
            elif kind == "rare_message":
                events += _rare_message(g, _random_time(g, 6, 22), rare_idx)
                rare_idx += 1
            else:
                fn = {"db_pool_exhaustion": _db_pool_exhaustion, "auth_bruteforce": _auth_bruteforce,
                      "http_500_spike": _http_500_spike, "timeout_cascade": _timeout_cascade,
                      "oom_restart_loop": _oom_restart_loop, "latency_spike": _latency_spike}[kind]
                events += fn(g, _random_time(g, 7, 22))
    return events


def generate(seed: int = 42, normal_events: int = 14_000) -> list[SyntheticEvent]:
    g = _Gen(seed)
    # Incident count scales with traffic so the anomaly rate stays ~4-5% at any size.
    scale = normal_events / 14_000
    events = _normal_traffic(g, normal_events) + _scheduled_normal_bursts(g) + _incidents(g, scale)
    events.sort(key=lambda e: e.timestamp)
    return events


def write_dataset(events: list[SyntheticEvent], log_path: Path, labels_path: Path) -> None:
    """Write the raw .log and a labels CSV keyed by 1-based line number."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8", newline="\n") as log, \
            labels_path.open("w", encoding="utf-8", newline="") as lab:
        writer = csv.writer(lab)
        writer.writerow(["line_number", "timestamp", "level", "service", "message", "is_anomaly", "anomaly_type"])
        for n, e in enumerate(events, start=1):
            log.write(e.to_line() + "\n")
            writer.writerow([n, e.timestamp.isoformat(), e.level, e.service, e.message,
                             int(e.is_anomaly), e.anomaly_type])
