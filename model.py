"""Дискретно-событийная модель балансировщика нагрузки (вариант 22)."""

from bisect import bisect_right
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from heapq import heappop, heappush
from itertools import accumulate
from math import ceil, isfinite, log, sqrt
from random import Random

ZONES = ("A1", "A2", "B1")
REGIONS = ("A", "A", "B")
RTT = (0.002, 0.008, 0.040)
POLICIES = ("global", "strict", "threshold")
FAIL, DONE, REPLY, TIMEOUT, REPAIR, PROBE, WIRE, ARRIVE, SAMPLE = range(9)
NEW, TRANSIT, QUEUE, SERVICE, BACK, OK, EXPIRED, REJECTED, ERROR = range(9)
OUTCOMES = {OK: "ok", EXPIRED: "timeout", REJECTED: "reject", ERROR: "error"}


@dataclass(frozen=True, slots=True)
class Config:
    rate: float = 180
    shares: tuple = (0.70, 0.20, 0.10)
    policy: str = "threshold"
    qsoft: int = 4
    qmax: int = 20
    channels: int = 4
    servers: tuple = (0, 0, 1, 1, 2, 2)
    service_mean: float = 0.080
    rtt: tuple = RTT
    deadline: float = 0.500
    period: float = 0.5
    horizon: int = 180
    warmup: int = 30
    outage: tuple | None = None
    batch: int = 1
    cv2: bool = False

    def __post_init__(self):
        if self.policy not in POLICIES or not 0 <= self.qsoft <= self.qmax:
            raise ValueError("Некорректная политика или порог очереди.")
        if not 0 <= self.warmup < self.horizon or self.channels < 1 or self.batch < 1:
            raise ValueError("Некорректный горизонт, прогрев, размер пачки или число каналов.")
        if not isfinite(self.rate) or self.rate < 0 or self.service_mean <= 0:
            raise ValueError("Некорректная интенсивность или время обслуживания.")
        if self.period <= 0 or self.deadline <= 0 or min(self.rtt) < 0:
            raise ValueError("Некорректный период, дедлайн или RTT.")
        if len(self.shares) != len(ZONES) or min(self.shares) < 0 or abs(sum(self.shares)-1) > 1e-9:
            raise ValueError("Доли источников должны быть неотрицательны и давать сумму 1.")
        if not self.servers or any(zone not in range(len(ZONES)) for zone in self.servers):
            raise ValueError("Не заданы экземпляры или указан неизвестный номер зоны.")
        if self.outage:
            start, stop = self.outage
            if not 0 <= start < stop <= self.horizon:
                raise ValueError("Интервал отказа должен лежать внутри горизонта.")


@dataclass(slots=True)
class Request:
    id: int
    arrival: float
    origin: int
    duration: float
    state: int = NEW
    target: int = -1
    half_rtt: float = 0
    cause: str = ""
    elapsed: float = 0


@dataclass(slots=True)
class Instance:
    zone: int
    up: bool = True
    healthy: bool = True
    active: dict = field(default_factory=dict)
    queue: OrderedDict = field(default_factory=OrderedDict)
    busy: int = 0
    last: float = 0
    busy_area: float = 0
    queue_area: float = 0
    max_queue: int = 0

    def integrate(self, now, start, end):
        # Накапливаем площадь состояния до его изменения.
        dt = max(0, min(now, end) - max(self.last, start))
        self.busy_area += self.busy * dt
        self.queue_area += len(self.queue) * dt
        self.last = now


def generate(config, seed):
    arrival_rng = Random(3 * seed)
    origin_rng = Random(3 * seed + 1)
    service_rng = Random(3 * seed + 2)
    if config.rate == 0:
        return []
    edges = list(accumulate(config.shares))[:-1]
    sigma2 = log(5)
    mu = log(config.service_mean) - sigma2 / 2
    t = 0
    trace = []
    while True:
        t += arrival_rng.expovariate(config.rate / config.batch)
        if t >= config.horizon:
            return trace
        for _ in range(config.batch):
            origin = bisect_right(edges, origin_rng.random())
            duration = (service_rng.lognormvariate(mu, sqrt(sigma2)) if config.cv2
                        else service_rng.expovariate(1 / config.service_mean))
            trace.append((t, origin, duration))


def locality(origin, destination):
    if origin == destination:
        return 0
    return 1 if REGIONS[origin] == REGIONS[destination] else 2


class Simulation:
    def __init__(self, config):
        self.cfg = config
        self.servers = [Instance(z) for z in config.servers]
        self.ranks = [[locality(z, s.zone) for s in self.servers] for z in range(len(ZONES))]
        self.limit = config.channels + config.qmax
        self.soft = config.channels + config.qsoft
        self.events = []
        self.serial = 0
        self.now = 0
        self.samples = {}
        self.requests = []

    def push(self, t, kind, request=None):
        self.serial += 1
        heappush(self.events, (t, kind, self.serial, request))

    def choose(self, request):
        candidates = [i for i, node in enumerate(self.servers)
                      if node.healthy and len(node.active) < self.limit]
        if not candidates:
            return -1
        ranks = self.ranks[request.origin]
        sizes = [len(s.active) for s in self.servers]
        if self.cfg.policy == "strict":
            pool = candidates
            keys = [(rank, n) for rank, n in zip(ranks, sizes)]
        elif self.cfg.policy == "threshold":
            below = [i for i in candidates if sizes[i] < self.soft]
            pool = below or candidates
            keys = list(zip(ranks, sizes)) if below else list(zip(sizes, ranks))
        else:
            pool = candidates
            keys = sizes
        best = min(keys[i] for i in pool)
        tied = [i for i in pool if keys[i] == best]
        return tied[request.id % len(tied)]

    def start(self, req, node):
        req.state = SERVICE
        node.busy += 1
        self.push(self.now + req.duration, DONE, req)

    def fill(self, node):
        while node.up and node.queue and node.busy < self.cfg.channels:
            _, request = node.queue.popitem(last=False)
            self.start(request, node)

    def finish(self, req, state, cause=""):
        if req.state in (TRANSIT, QUEUE, SERVICE):
            node = self.servers[req.target]
            node.integrate(self.now, self.cfg.warmup, self.cfg.horizon)
            del node.active[req.id]
            if req.state == QUEUE:
                del node.queue[req.id]
            elif req.state == SERVICE:
                node.busy -= 1
            self.fill(node)
        req.state = state
        req.cause = cause
        req.elapsed = self.now - req.arrival

    def dispatch(self, kind, req):
        cfg = self.cfg
        if kind == ARRIVE:
            target = self.choose(req)
            if target < 0:
                self.finish(req, REJECTED)
                return
            node = self.servers[target]
            req.target = target
            req.half_rtt = cfg.rtt[self.ranks[req.origin][target]] / 2
            req.state = TRANSIT
            node.active[req.id] = req
            self.push(self.now + req.half_rtt, WIRE, req)
            if isfinite(cfg.deadline):
                self.push(self.now + cfg.deadline, TIMEOUT, req)
        elif kind == WIRE and req.state == TRANSIT:
            node = self.servers[req.target]
            if not node.up:
                self.finish(req, ERROR, "stale")
                return
            node.integrate(self.now, cfg.warmup, cfg.horizon)
            if node.busy < cfg.channels:
                self.start(req, node)
            else:
                req.state = QUEUE
                node.queue[req.id] = req
                if cfg.warmup <= self.now < cfg.horizon:
                    node.max_queue = max(node.max_queue, len(node.queue))
        elif kind == DONE and req.state == SERVICE:
            node = self.servers[req.target]
            node.integrate(self.now, cfg.warmup, cfg.horizon)
            del node.active[req.id]
            node.busy -= 1
            req.state = BACK
            self.fill(node)
            self.push(self.now + req.half_rtt, REPLY, req)
        elif kind == REPLY and req.state == BACK:
            self.finish(req, OK)
        elif kind == TIMEOUT and req.state < OK:
            self.finish(req, EXPIRED)
        elif kind in (FAIL, REPAIR):
            for node in self.servers:
                if node.zone == 0:
                    node.up = kind == REPAIR
                    if kind == FAIL:
                        for active_request in list(node.active.values()):
                            self.finish(active_request, ERROR, "outage")
        elif kind == PROBE:
            for node in self.servers:
                node.healthy = node.up
        elif kind == SAMPLE:
            self.samples[int(self.now)] = [sum(len(s.queue) for s in self.servers if s.zone == z)
                                           for z in range(len(ZONES))]

    def check(self):
        for node in self.servers:
            assert 0 <= node.busy <= self.cfg.channels
            assert len(node.queue) <= self.cfg.qmax
            assert len(node.active) <= self.limit
            states = [req.state for req in node.active.values()]
            assert states.count(SERVICE) == node.busy
            assert states.count(QUEUE) == len(node.queue)
            assert all(s in (TRANSIT, QUEUE, SERVICE) for s in states)
            assert not node.queue or node.busy == self.cfg.channels or not node.up

    def run(self, trace, audit=False):
        cfg = self.cfg
        self.requests = [Request(i, t, z, s) for i, (t, z, s) in enumerate(trace)]
        arriving = iter(self.requests)
        first = next(arriving, None)
        if first is not None:
            self.push(first.arrival, ARRIVE, first)
        if cfg.outage:
            self.push(cfg.outage[0], FAIL)
            self.push(cfg.outage[1], REPAIR)
            probe = 0
            while (probe + 0.5) * cfg.period < cfg.horizon:
                self.push((probe + 0.5) * cfg.period, PROBE)
                probe += 1
            for t in range(cfg.warmup + 1, cfg.horizon):
                self.push(t, SAMPLE)
        self.push(cfg.warmup, SAMPLE)
        while self.events:
            self.now, kind, _, req = heappop(self.events)
            self.dispatch(kind, req)
            if kind == SAMPLE and self.now == cfg.warmup:
                for node in self.servers:
                    node.max_queue = max(node.max_queue, len(node.queue))
            if kind == ARRIVE:
                following = next(arriving, None)
                if following is not None:
                    self.push(following.arrival, ARRIVE, following)
            if audit:
                self.check()
        for node in self.servers:
            node.integrate(cfg.horizon, cfg.warmup, cfg.horizon)
            assert not node.active and not node.queue and node.busy == 0
        assert all(req.state in OUTCOMES for req in self.requests)
        return self.statistics()

    def statistics(self):
        cfg = self.cfg
        cohort = [q for q in self.requests if cfg.warmup <= q.arrival < cfg.horizon]
        summary = summarize(cohort, self.servers)
        interval = cfg.horizon - cfg.warmup
        summary["util"] = sum(s.busy_area for s in self.servers) / (len(self.servers) * cfg.channels * interval)
        summary["queue"] = sum(s.queue_area for s in self.servers) / (len(self.servers) * interval)
        summary["max_queue"] = max(s.max_queue for s in self.servers)
        for z, zone in enumerate(ZONES):
            members = [s for s in self.servers if s.zone == z]
            summary["util_" + zone] = (sum(s.busy_area for s in members) /
                                       (len(members) * cfg.channels * interval) if members else None)
        if not cfg.outage:
            return summary, [], []
        by_sec = [[] for _ in range(cfg.horizon)]
        for req in cohort:
            by_sec[int(req.arrival)].append(req)
        profile = []
        for t in range(cfg.warmup, cfg.horizon):
            values = summarize(by_sec[t], self.servers)
            values.update(second=t)
            values.update({"queue_" + zone: q for zone, q in zip(ZONES, self.samples[t])})
            profile.append(values)
        start, stop = cfg.outage
        bands = ((cfg.warmup, start, "before"), (start, stop, "down"), (stop, cfg.horizon, "after"))
        phases = [{"phase": phase, **summarize([q for q in cohort if left <= q.arrival < right], self.servers)}
                  for left, right, phase in bands]
        for t in range(max(ceil(stop), cfg.warmup), cfg.horizon - 9):
            series = profile[t - cfg.warmup:t - cfg.warmup + 10]
            n = sum(second["arrivals"] for second in series)
            if n and sum(second["ok"] for second in series) / n >= 0.99:
                summary["recovery"] = t - stop
                break
        else:
            summary["recovery"] = None
        return summary, profile, phases


def summarize(requests, servers):
    counts = {name: 0 for name in OUTCOMES.values()}
    routes = [0, 0, 0]
    destinations = [0, 0, 0]
    success = []
    stale = 0
    outage = 0
    for req in requests:
        counts[OUTCOMES[req.state]] += 1
        if req.state == OK:
            success.append(req.elapsed)
        if req.target >= 0:
            zone = servers[req.target].zone
            routes[locality(req.origin, zone)] += 1
            destinations[zone] += 1
        stale += req.cause == "stale"
        outage += req.cause == "outage"
    n = len(requests)
    routed = sum(routes)
    assert n == sum(counts.values())
    assert counts["error"] == stale + outage
    success.sort()
    return {"arrivals": n, "routed": routed, **counts, "stale": stale, "outage_error": outage,
            "pok": counts["ok"] / n if n else None,
            "p95": success[ceil(0.95 * len(success)) - 1] * 1000 if success else None,
            "mean_ms": sum(success) * 1000 / len(success) if success else None,
            "local": routes[0] / routed if routed else None,
            "same_region": routes[1] / routed if routed else None,
            "remote": routes[2] / routed if routed else None,
            **{"to_" + z: count for z, count in zip(ZONES, destinations)}}


def analytic(rate=48, service_mean=0.080, c=4, capacity=6):
    weights = [1.0]
    for n in range(1, capacity + 1):
        weights.append(weights[-1] * rate * service_mean / min(n, c))
    total = sum(weights)
    pi = [w / total for w in weights]
    reject = pi[-1]
    jobs = sum(n * p for n, p in enumerate(pi))
    return {"reject_rate": reject,
            "util": sum(min(n, c) * p for n, p in enumerate(pi)) / c,
            "queue": sum(max(n - c, 0) * p for n, p in enumerate(pi)),
            "mean_ms": 1000 * jobs / (rate * (1 - reject))}


def self_test():
    from math import isclose
    cfg = Config(servers=(0,), warmup=0, horizon=10)
    # Запрос без очереди, пустой поток и ответ ровно на границе дедлайна.
    m, _, _ = Simulation(cfg).run([(1, 0, 0.08)], audit=True)
    assert m["ok"] == 1 and isclose(m["mean_ms"], 82)
    m, _, _ = Simulation(cfg).run([], audit=True)
    assert m["arrivals"] == 0 and m["util"] == 0 and m["p95"] is None
    simple = replace(cfg, channels=1, qmax=1, qsoft=0, rtt=(0, 0, 0))
    m, _, _ = Simulation(simple).run([(1, 0, 0.5)], audit=True)
    assert m["ok"] == 1
    m, _, _ = Simulation(simple).run([(1, 0, 0.8), (1.1, 0, 0.1), (1.2, 0, 0.1)], audit=True)
    assert (m["ok"], m["timeout"], m["reject"], m["max_queue"]) == (1, 1, 1, 1)
    # Ошибка при отказе, устаревший снимок, отказ в приёме и возврат после пробы.
    fail_cfg = replace(cfg, outage=(2, 4))
    sequence = [(1.9, 0, 0.3), (2.1, 0, 0.1), (2.5, 0, 0.1),
                (4.1, 0, 0.1), (4.5, 0, 0.1)]
    m, _, _ = Simulation(fail_cfg).run(sequence, audit=True)
    assert (m["outage_error"], m["stale"], m["reject"], m["ok"]) == (1, 1, 2, 1)
    # Ответ уже в сети при отказе. Приход до горизонта, ответ после горизонта.
    m, _, _ = Simulation(fail_cfg).run([(1.97, 0, 0.0285), (9.99, 0, 0.1)], audit=True)
    assert m["ok"] == 2
    # При одинаковой локальности все три правила совпадают.
    equal = replace(cfg, servers=(0, 0), rate=60)
    trace = generate(equal, 3)
    assert Simulation(equal).run(trace, audit=True)[0] == Simulation(replace(equal, policy="global")).run(trace)[0]
    assert Simulation(equal).run(trace)[0] == Simulation(replace(equal, policy="strict")).run(trace)[0]
    print("Контрольные случаи пройдены.")


if __name__ == "__main__":
    self_test()
