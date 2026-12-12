"""Agent-based model of multi-modal MaaS in a stylised Dubai network.

Conditions (common random numbers across conditions for each seed):
  B0  posted fares, first-come-first-served choice, centralised clearing house
  B1  posted fares, central broker (full-information greedy welfare assignment), clearing house
  A1  agentic negotiation (operator agents quote load-dependent prices, bounded concession), clearing house
  P   agentic negotiation + atomic escrow settlement (MaaSSettlement contract model)
All monetary values in AED. All parameters are illustrative and must be calibrated (see README).
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field, replace
import numpy as np

# ---------------------------------------------------------------- network
ZONES = ["DXB Airport", "Deira", "Bur Dubai", "Downtown", "Business Bay", "DIFC", "Al Quoz",
         "Al Barsha", "Internet City", "Marina/JLT", "Mirdif", "Al Qusais"]
XY = np.array([(12, 6), (8, 7), (6, 6), (3, 2), (4, 1), (4, 3), (0, -2), (-4, -5), (-8, -8),
               (-10, -10), (16, 3), (14, 9)], float)
DEIRA_SIDE = {0, 1, 10, 11}
RED = [10, 0, 1, 2, 5, 3, 4, 6, 7, 8, 9]
GREEN = [11, 1, 2]
ATTRACT = np.array([1.2, 1.0, 1.0, 1.6, 1.3, 1.5, 0.6, 0.9, 1.2, 1.1, 0.5, 0.6])  # destination weight
PRODUCE = np.array([0.4, 1.2, 1.1, 0.6, 0.8, 0.4, 0.8, 1.0, 0.6, 1.3, 1.1, 1.2])  # origin weight
MODES = ["metro", "bus", "taxi", "scooter", "abra"]


def dist(a, b):
    return float(np.hypot(*(XY[a] - XY[b])))


def road_km(a, b):
    d = 1.3 * dist(a, b)
    if (a in DEIRA_SIDE) != (b in DEIRA_SIDE):
        d += 2.0  # creek crossing detour
    return d


def metro_path(a, b):
    """Return list of directed segments (line, i, j) or None."""
    for line, seq in (("R", RED), ("G", GREEN)):
        if a in seq and b in seq:
            i, j = seq.index(a), seq.index(b)
            step = 1 if j > i else -1
            return [(line, seq[k], seq[k + step]) for k in range(i, j, step)]
    # one transfer at Deira(1) or Bur Dubai(2) between lines
    for hub in (1, 2):
        if a in GREEN and b in RED and a != hub:
            return metro_path(a, hub) + metro_path(hub, b) if a != b else None
        if a in RED and b in GREEN and b != hub:
            return metro_path(a, hub) + metro_path(hub, b)
    return None


# ---------------------------------------------------------------- parameters
@dataclass
class Params:
    n_trips: int = 6000
    steps: int = 24                    # 10-min steps, 06:00-10:00
    demand_mult: float = 1.0
    # capacities per 10-min step (scaled synthetic units)
    metro_seg_cap: int = 45
    bus_zone_cap: int = 12
    taxi_fleet: int = 200
    scooter_per_zone: int = 10
    abra_cap: int = 15
    road_cap: float = 1.0              # normalised; background V/C profile below
    # speeds km/h, headways min
    v_metro: float = 40; v_bus: float = 18; v_taxi: float = 38; v_scoot: float = 14; v_walk: float = 4.8; v_abra: float = 8
    h_metro: float = 4; h_bus: float = 12; h_abra: float = 8
    # posted fares (illustrative)
    price_cap_mult: float = 1.30       # regulatory cap on agentic quotes vs posted fare
    kappa: float = 0.8                 # load sensitivity of operator quotes
    target_util: float = 0.6
    rounds: int = 3                    # negotiation rounds
    max_itins_negotiated: int = 3
    # failures per booked leg
    fail: dict = field(default_factory=lambda: dict(metro=0.002, bus=0.01, taxi=0.03, scooter=0.05, abra=0.005))
    fail_scale: float = 1.0
    # settlement
    fee_bps: int = 100
    penalty_bps: int = 2000
    block_time_s: float = 2.0
    grace_min: float = 30.0
    ch_cycle_h: float = 24.0           # clearing-house batch cycle
    ch_lag_h: float = 48.0             # T+2 payment lag after cutoff
    ch_record_error: float = 0.005     # per-leg mismatch probability between operator and platform records
    gas: dict = field(default_factory=lambda: dict(book_per_leg=0, book_base=0, confirm=0, settle_base=0, settle_per_leg=0))


def posted_fare(mode, km, minutes):
    if mode == "metro":
        return min(3.0 + 0.30 * km, 7.5)
    if mode == "bus":
        return min(3.0 + 0.15 * km, 7.5)
    if mode == "taxi":
        return max(12.0, 5.0 + 2.0 * km)
    if mode == "scooter":
        return 3.0 + 0.6 * minutes
    if mode == "abra":
        return 1.0
    raise ValueError(mode)


FLOOR = dict(metro=0.6, bus=0.6, taxi=0.8, scooter=0.7, abra=1.0)


def op_cost(mode, km):
    return dict(metro=0.5 + 0.05 * km, bus=1.0 + 0.10 * km, taxi=2.0 + 1.2 * km,
                scooter=1.0 + 0.3 * km, abra=0.5)[mode]


# ---------------------------------------------------------------- itineraries
@dataclass
class Leg:
    mode: str
    km: float
    ivt: float        # minutes in vehicle
    wait: float       # minutes
    walk: float       # minutes
    resources: list   # list of (key, step_offset)
    posted: float
    price: float = 0.0


def build_itins(o, d, acc_m, acc_b, p: Params, congestion):
    """Candidate itineraries for one traveller. acc_m/acc_b: access distance (km) to metro / bus stop."""
    its = []
    rk = road_km(o, d)
    tt = rk / (p.v_taxi * 1.0) * 60 * congestion
    its.append(("taxi", [Leg("taxi", rk, tt, 4, 0, [("taxi", 0)], posted_fare("taxi", rk, tt))]))
    bt = rk / p.v_bus * 60 * congestion
    its.append(("bus", [Leg("bus", rk, bt, p.h_bus / 2, acc_b * 2 / p.v_walk * 60, [(("bus", o), 0)],
                            posted_fare("bus", rk, bt))]))
    path = metro_path(o, d)
    if path:
        mk = sum(dist(a, b) for _, a, b in path) * 1.1
        mt = mk / p.v_metro * 60 + 3 * (len({l for l, _, _ in path}) - 1)
        res = [(("metro",) + s, int(k * (mt / len(path)) // 10)) for k, s in enumerate(path)]
        ml = Leg("metro", mk, mt, p.h_metro / 2, 0, res, posted_fare("metro", mk, mt))
        for am in ("walk", "scooter", "taxi"):
            for em in ("walk", "scooter"):
                legs, walk = [], 0.0
                if am == "walk":
                    walk += acc_m / p.v_walk * 60
                elif am == "scooter":
                    t = acc_m / p.v_scoot * 60
                    legs.append(Leg("scooter", acc_m, t, 2, 0, [(("scoot", o), 0)], posted_fare("scooter", acc_m, t)))
                else:
                    t = acc_m * 1.3 / p.v_taxi * 60 * congestion
                    legs.append(Leg("taxi", acc_m * 1.3, t, 4, 0, [("taxi", 0)], posted_fare("taxi", acc_m * 1.3, t)))
                m = replace(ml, walk=walk)
                legs.append(m)
                eg = acc_m * 0.8
                if em == "walk":
                    m.walk += eg / p.v_walk * 60
                else:
                    t = eg / p.v_scoot * 60
                    off = int((mt + 10) // 10)
                    legs.append(Leg("scooter", eg, t, 2, 0, [(("scoot", d), off)], posted_fare("scooter", eg, t)))
                its.append((f"{am}+metro+{em}", legs))
    if (o in DEIRA_SIDE) != (d in DEIRA_SIDE) and {o, d} & {1, 2}:
        # abra across the creek + bus for the remainder
        legs = [Leg("abra", 0.8, 0.8 / p.v_abra * 60, p.h_abra / 2, 1.2 / p.v_walk * 60 * 2, [(("abra", o in DEIRA_SIDE), 0)], 1.0)]
        rest_a, rest_b = (2, d) if o in DEIRA_SIDE else (o, 1)
        other = d if o in (1, 2) else o
        rest = road_km(1 if o in DEIRA_SIDE else 2, d) if o in (1, 2) else road_km(o, 2 if o not in DEIRA_SIDE else 1)
        if rest > 1.0:
            t = rest / p.v_bus * 60 * congestion
            legs.append(Leg("bus", rest, t, p.h_bus / 2, 0, [(("bus", 2 if o in DEIRA_SIDE else o), 1)], posted_fare("bus", rest, t)))
        its.append(("abra+bus" if len(legs) > 1 else "abra", legs))
    return its


# ---------------------------------------------------------------- population
def make_population(p: Params, rng):
    n = int(p.n_trips * p.demand_mult)
    po = PRODUCE / PRODUCE.sum()
    o = rng.choice(len(ZONES), n, p=po)
    d = np.empty(n, int)
    for k in range(n):
        w = ATTRACT * np.exp(-np.array([dist(o[k], j) for j in range(len(ZONES))]) / 12.0)
        w[o[k]] = 0
        d[k] = rng.choice(len(ZONES), p=w / w.sum())
    peak = np.exp(-0.5 * ((np.arange(p.steps) - 12) / 5.0) ** 2)
    t = rng.choice(p.steps, n, p=peak / peak.sum())
    income = rng.choice(3, n, p=[0.35, 0.45, 0.20])
    vot = np.array([25, 50, 110])[income] * rng.lognormal(0, 0.3, n) / 60.0   # AED per minute
    car = rng.random(n) < np.array([0.35, 0.65, 0.9])[income]
    acc_m = rng.uniform(0.3, 2.5, n)
    acc_b = rng.uniform(0.1, 0.8, n)
    fail_u = rng.random((n, 4))       # common random numbers for leg failures
    rec_u = rng.random((n, 4))        # common random numbers for record mismatches
    order_u = rng.random(n)
    return dict(n=n, o=o, d=d, t=t, vot=vot, car=car, acc_m=acc_m, acc_b=acc_b,
                fail_u=fail_u, rec_u=rec_u, order_u=order_u, income=income)


def background_vc(step, steps):
    return 0.55 + 0.45 * math.exp(-0.5 * ((step - 12) / 4.0) ** 2)


def outside_cost(pop, k, p, congestion):
    o, d = pop["o"][k], pop["d"][k]
    rk = road_km(o, d)
    if pop["car"][k]:
        tmin = rk / p.v_taxi * 60 * congestion + 6  # parking search
        money = 0.30 * rk + (6.0 if rk > 8 else 0.0) + 10.0  # fuel + toll + parking (illustrative)
        return money + pop["vot"][k] * tmin
    return 30.0 + pop["vot"][k] * 60.0 + 0.5 * rk  # no car: forgo/other arrangements (illustrative)


def time_cost(legs, vot):
    ivt = sum(l.ivt for l in legs); wait = sum(l.wait for l in legs); walk = sum(l.walk for l in legs)
    return vot * (ivt + 1.5 * wait + 2.0 * walk + 5.0 * (len(legs) - 1))


# ---------------------------------------------------------------- capacity state
class Capacity:
    def __init__(self, p: Params):
        self.p = p
        self.use = {}
        self.taxi_busy = np.zeros(p.steps + 20)
        self.scoot_busy = {}

    def cap(self, key):
        p = self.p
        if key == "taxi":
            return p.taxi_fleet
        k0 = key[0]
        return dict(metro=p.metro_seg_cap, bus=p.bus_zone_cap, scoot=p.scooter_per_zone, abra=p.abra_cap)[k0]

    def used(self, key, s):
        if key == "taxi":
            return self.taxi_busy[s]
        return self.use.get((key, s), 0)

    def util(self, leg, t0):
        return max(self.used(k, t0 + off) / self.cap(k) for k, off in leg.resources)

    def feasible(self, legs, t0):
        return all(self.used(k, t0 + off) + 1 <= self.cap(k) for l in legs for k, off in l.resources)

    def take(self, legs, t0):
        for l in legs:
            dur = max(1, int(math.ceil((l.ivt + l.wait) / 10)))
            for k, off in l.resources:
                s = t0 + off
                if k == "taxi":
                    self.taxi_busy[s:s + dur] += 1
                elif k[0] == "scoot":
                    for q in range(dur):
                        self.use[(k, s + q)] = self.use.get((k, s + q), 0) + 1
                else:
                    self.use[(k, s)] = self.use.get((k, s), 0) + 1


# ---------------------------------------------------------------- operator agent pricing
def quote(leg, cap: Capacity, t0, p: Params):
    u = cap.util(leg, t0)
    q = leg.posted * (1 + p.kappa * (u - p.target_util))
    lo, hi = FLOOR[leg.mode] * leg.posted, max(FLOOR[leg.mode], p.price_cap_mult) * leg.posted
    if leg.mode == "abra":
        lo = hi = leg.posted
    return float(min(max(q, lo), hi)), lo, u


def negotiate(legs, wtp, cap, t0, p: Params):
    """Bounded alternating concession. Returns (agreed per-leg prices or None, rounds used, messages)."""
    qs = [quote(l, cap, t0, p) for l in legs]
    asks0 = np.array([q for q, _, _ in qs]); floors = np.array([lo for _, lo, _ in qs])
    idle = np.array([1 - u for _, _, u in qs])
    msgs = 2 * len(legs)  # request-for-quote + quote
    if asks0.sum() <= wtp:
        return asks0, 0, msgs
    if p.rounds == 0:
        return None, 0, msgs
    for r in range(1, p.rounds + 1):
        beta = 0.5 + 2.0 * np.clip(idle, 0, 1)   # idle operators concede faster (conceder), busy ones Boulware
        asks = floors + (asks0 - floors) * (1 - (r / p.rounds) ** (1 / beta))
        bid = wtp * (0.85 + 0.15 * r / p.rounds)
        msgs += 2 * len(legs) + 1
        if asks.sum() <= bid:
            return asks, r, msgs
    return None, p.rounds, msgs


# ---------------------------------------------------------------- main loop
def run(p: Params, seed: int, condition: str):
    rng = np.random.default_rng(seed)
    pop = make_population(p, rng)
    cap = Capacity(p)
    agentic = condition in ("A1", "P")
    onchain = condition == "P"
    n = pop["n"]
    rec = dict(served=0, cs=0.0, revenue={m: 0.0 for m in MODES}, opcost={m: 0.0 for m in MODES},
               legs=0, multimodal=0, rejected_cap=0, rounds=[], msgs=0, failures=0, refund_amt=0.0,
               refund_latency_h=[], finality_h=[], mismatches=0, float_aed_h=0.0, gas=0, mode_main={},
               paid=0.0, outside=0, fare_paid=[], gencost=[])
    taxi_active = 0.0
    for s in range(p.steps):
        idx = np.where(pop["t"] == s)[0]
        cong = 1 + 0.15 * (background_vc(s, p.steps) + cap.taxi_busy[s] / (p.taxi_fleet * 4)) ** 4
        idx = idx[np.argsort(pop["order_u"][idx])]
        options = {}
        for k in idx:
            its = build_itins(pop["o"][k], pop["d"][k], pop["acc_m"][k], pop["acc_b"][k], p, cong)
            options[k] = (its, outside_cost(pop, k, p, cong))
        if condition == "B1":
            # central broker: order by potential surplus at posted fares (full information)
            def best_surplus(k):
                its, oc = options[k]
                return max(oc - (sum(l.posted for l in legs) + time_cost(legs, pop["vot"][k])) for _, legs in its)
            idx = sorted(idx, key=lambda k: -best_surplus(k))
        for k in idx:
            its, oc = options[k]
            vot = pop["vot"][k]
            chosen = None
            if not agentic:
                ranked = sorted(its, key=lambda it: sum(l.posted for l in it[1]) + time_cost(it[1], vot))
                for name, legs in ranked:
                    g = sum(l.posted for l in legs) + time_cost(legs, vot)
                    if g >= oc:
                        break
                    if cap.feasible(legs, s):
                        for l in legs:
                            l.price = l.posted
                        chosen = (name, legs, g)
                        break
                    rec["rejected_cap"] += 1
            else:
                scored = []
                for name, legs in its:
                    if not cap.feasible(legs, s):
                        rec["rejected_cap"] += 1
                        continue
                    qsum = sum(quote(l, cap, s, p)[0] for l in legs)
                    scored.append((qsum + time_cost(legs, vot), name, legs))
                scored.sort(key=lambda x: x[0])
                for _, name, legs in scored[: p.max_itins_negotiated]:
                    wtp = oc - time_cost(legs, vot)
                    if wtp <= sum(FLOOR[l.mode] * l.posted for l in legs):
                        continue
                    prices, r, m = negotiate(legs, wtp, cap, s, p)
                    rec["msgs"] += m
                    if prices is not None:
                        for l, pr in zip(legs, prices):
                            l.price = float(pr)
                        rec["rounds"].append(r)
                        chosen = (name, legs, float(sum(prices)) + time_cost(legs, vot))
                        break
            if chosen is None:
                rec["outside"] += 1
                continue
            name, legs, g = chosen
            cap.take(legs, s)
            rec["served"] += 1
            rec["legs"] += len(legs)
            rec["multimodal"] += len({l.mode for l in legs}) > 1
            main = [l.mode for l in legs if l.mode in ("metro", "bus", "abra")] or ["taxi"]
            rec["mode_main"][main[0]] = rec["mode_main"].get(main[0], 0) + 1
            fare = sum(l.price for l in legs)
            rec["fare_paid"].append(fare)
            # trip timeline
            t_start_h = 6 + s / 6
            dur_min = sum(l.ivt + l.wait + l.walk for l in legs)
            t_end_h = t_start_h + dur_min / 60
            extra = 0.0
            for i, l in enumerate(legs):
                failed = pop["fail_u"][k, i] < p.fail[l.mode] * p.fail_scale
                if failed:
                    rec["failures"] += 1
                    rem = l.km
                    extra += posted_fare("taxi", rem, 0) + vot * 10  # substitute taxi + delay
                    pen = l.price * p.penalty_bps / 10_000
                    rec["refund_amt"] += l.price
                    extra -= pen  # compensation from operator bond
                    if onchain:
                        lat = p.grace_min / 60 + p.block_time_s / 3600
                    else:
                        cutoff = math.ceil(t_end_h / p.ch_cycle_h) * p.ch_cycle_h
                        lat = cutoff - t_end_h + p.ch_lag_h
                    rec["refund_latency_h"].append(lat)
                    rec["float_aed_h"] += l.price * lat
                else:
                    rec["revenue"][l.mode] += l.price * (1 - p.fee_bps / 10_000)
                    rec["opcost"][l.mode] += op_cost(l.mode, l.km)
                    if onchain:
                        lat = (t_end_h - (t_start_h + sum(x.ivt + x.wait + x.walk for x in legs[:i + 1]) / 60)) \
                            + p.block_time_s / 3600  # leg paid when trip settles (last confirmation)
                    else:
                        cutoff = math.ceil(t_end_h / p.ch_cycle_h) * p.ch_cycle_h
                        lat = cutoff - t_end_h + p.ch_lag_h
                        if pop["rec_u"][k, i] < p.ch_record_error:
                            rec["mismatches"] += 1
                    rec["finality_h"].append(lat)
                    rec["float_aed_h"] += l.price * lat
            if onchain:
                gg = p.gas
                rec["gas"] += gg["book_base"] + gg["book_per_leg"] * len(legs) + \
                    gg["confirm"] * len(legs) + gg["settle_base"] + gg["settle_per_leg"] * len(legs)
            realised = g + extra
            rec["gencost"].append(realised)
            rec["cs"] += oc - realised
    return summarise(rec, n, p)


def summarise(rec, n, p):
    rev = sum(rec["revenue"].values()); cost = sum(rec["opcost"].values())
    served = max(rec["served"], 1)
    out = dict(
        n=n, maas_share=rec["served"] / n, multimodal_share=rec["multimodal"] / served,
        cs_per_trip=rec["cs"] / n, revenue=rev, op_profit=rev - cost, welfare_per_trip=(rec["cs"] + rev - cost) / n,
        mean_fare=float(np.mean(rec["fare_paid"])) if rec["fare_paid"] else 0.0,
        legs_per_trip=rec["legs"] / served, cap_rejections=rec["rejected_cap"],
        mean_rounds=float(np.mean(rec["rounds"])) if rec["rounds"] else 0.0,
        msgs_per_trip=rec["msgs"] / n, failures=rec["failures"], refund_aed=rec["refund_amt"],
        refund_latency_h=float(np.mean(rec["refund_latency_h"])) if rec["refund_latency_h"] else 0.0,
        finality_h=float(np.mean(rec["finality_h"])) if rec["finality_h"] else 0.0,
        float_aed_h_per_trip=rec["float_aed_h"] / served, mismatches=rec["mismatches"],
        gas_per_trip=rec["gas"] / served,
    )
    for m in MODES:
        out[f"rev_{m}"] = rec["revenue"][m]
    for m in ("metro", "bus", "taxi", "abra"):
        out[f"main_{m}"] = rec["mode_main"].get(m, 0) / served
    return out
