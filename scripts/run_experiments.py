"""Run all experiments reported in the paper. Usage: python scripts/run_experiments.py [--quick]"""
import json, sys
from pathlib import Path
from dataclasses import replace
import numpy as np, pandas as pd
from scipy import stats
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from maas.sim import Params, run

R = Path(__file__).resolve().parents[1] / "results"
R.mkdir(exist_ok=True)
QUICK = "--quick" in sys.argv
SEEDS = list(range(3 if QUICK else 20))
SEEDS_S = list(range(2 if QUICK else 10))
COND = ["B0", "B1", "A1", "P"]

base = Params()
g = json.loads((R / "gas.json").read_text())["gas_model"]
base.gas = g


def ci(x):
    x = np.asarray(x, float); m = x.mean()
    h = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1 else 0.0
    return m, h


def grid(name, rows_spec):
    rows = []
    for spec, p, conds, seeds in rows_spec:
        for c in conds:
            for s in seeds:
                r = run(p, s, c); r.update(spec); r.update(condition=c, seed=s); rows.append(r)
    df = pd.DataFrame(rows); df.to_csv(R / f"{name}.csv", index=False); return df


# E1 main comparison
e1 = grid("e1_main", [({}, base, COND, SEEDS)])
summ = {}
for c in COND:
    d = e1[e1.condition == c]
    summ[c] = {k: ci(d[k]) for k in ["maas_share", "multimodal_share", "cs_per_trip", "revenue", "op_profit",
                                    "welfare_per_trip", "mean_fare", "mean_rounds", "msgs_per_trip", "failures",
                                    "refund_latency_h", "finality_h", "float_aed_h_per_trip", "mismatches",
                                    "gas_per_trip", "main_metro", "main_bus", "main_taxi", "main_abra"]}
# paired differences vs B0 and vs B1 (common random numbers)
paired = {}
for ref in ["B0", "B1"]:
    for c in ["B1", "A1", "P"]:
        if c == ref:
            continue
        a = e1[e1.condition == c].sort_values("seed"); b = e1[e1.condition == ref].sort_values("seed")
        for k in ["maas_share", "cs_per_trip", "welfare_per_trip", "op_profit", "revenue"]:
            dlt = a[k].values - b[k].values
            t = stats.ttest_rel(a[k].values, b[k].values)
            m, h = ci(dlt)
            paired[f"{c}-{ref}:{k}"] = dict(mean=m, ci=h, p=float(t.pvalue) if np.isfinite(t.pvalue) else None)
(R / "e1_summary.json").write_text(json.dumps(dict(summary=summ, paired=paired), indent=2))

# E2 demand sensitivity
e2 = grid("e2_demand", [({"demand_mult": m}, replace(base, demand_mult=m), ["B0", "B1", "P"], SEEDS_S)
                        for m in [0.6, 0.8, 1.0, 1.2, 1.4]])
# E3 negotiation design: rounds and regulatory price cap
e3 = grid("e3_negotiation", [({"rounds": r, "price_cap_mult": cp}, replace(base, rounds=r, price_cap_mult=cp), ["P"], SEEDS_S)
                             for r in [0, 1, 3, 5] for cp in [1.0, 1.15, 1.3, 1.5]])
# E4 failure sensitivity (settlement)
e4 = grid("e4_failure", [({"fail_scale": f}, replace(base, fail_scale=f), ["A1", "P"], SEEDS_S) for f in [0.0, 1.0, 2.0, 4.0]])
print("done")
