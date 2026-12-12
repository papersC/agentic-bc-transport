import json, sys
from pathlib import Path
import pandas as pd, numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy import stats
R = Path(__file__).resolve().parents[1] / "results"; F = Path(__file__).resolve().parents[1] / "figures"; F.mkdir(exist_ok=True)
plt.rcParams.update({"font.size": 9, "figure.dpi": 150})
LAB = {"B0": "B0 posted/FCFS", "B1": "B1 central broker", "A1": "A1 agentic+clearing", "P": "P agentic+on-chain"}

def ci(x):
    x = np.asarray(x, float); return x.mean(), stats.t.ppf(.975, len(x)-1)*x.std(ddof=1)/np.sqrt(len(x))

e2 = pd.read_csv(R/"e2_demand.csv")
fig, ax = plt.subplots(1, 2, figsize=(7, 2.8))
for c in ["B0", "B1", "P"]:
    for j, k in enumerate(["maas_share", "welfare_per_trip"]):
        g = e2[e2.condition == c].groupby("demand_mult")[k]
        m = g.mean(); h = g.apply(lambda x: ci(x)[1])
        ax[j].errorbar(m.index, m.values, yerr=h.values, marker="o", ms=3, capsize=2, label=LAB[c])
ax[0].set_ylabel("MaaS share of trips"); ax[1].set_ylabel("Welfare per trip (AED)")
for a in ax: a.set_xlabel("Demand multiplier")
ax[0].legend(frameon=False); fig.tight_layout(); fig.savefig(F/"fig_demand.pdf")

e3 = pd.read_csv(R/"e3_negotiation.csv")
fig, ax = plt.subplots(1, 2, figsize=(7, 2.8))
for r in sorted(e3.rounds.unique()):
    for j, k in enumerate(["maas_share", "op_profit"]):
        g = e3[e3.rounds == r].groupby("price_cap_mult")[k]
        ax[j].errorbar(g.mean().index, g.mean().values, yerr=g.apply(lambda x: ci(x)[1]).values, marker="o", ms=3, capsize=2, label=f"R={r}")
ax[0].set_ylabel("MaaS share of trips"); ax[1].set_ylabel("Operator profit (AED, 4 h)")
for a in ax: a.set_xlabel("Regulatory price cap (x posted fare)")
ax[0].legend(frameon=False); fig.tight_layout(); fig.savefig(F/"fig_negotiation.pdf")

e4 = pd.read_csv(R/"e4_failure.csv")
fig, ax = plt.subplots(1, 2, figsize=(7, 2.8))
for c in ["A1", "P"]:
    for j, k in enumerate(["refund_latency_h", "float_aed_h_per_trip"]):
        g = e4[e4.condition == c].groupby("fail_scale")[k]
        ax[j].errorbar(g.mean().index, g.mean().values, yerr=g.apply(lambda x: ci(x)[1]).values, marker="o", ms=3, capsize=2, label=LAB[c])
ax[0].set_ylabel("Mean refund latency (h)"); ax[1].set_ylabel("Funds in transit (AED h per trip)")
for a in ax: a.set_xlabel("Leg-failure multiplier"); a.set_yscale("log")
ax[0].legend(frameon=False); fig.tight_layout(); fig.savefig(F/"fig_failure.pdf")

gj = json.loads((R/"gas.json").read_text())["by_legs"]
L = sorted(int(k) for k in gj)
fig, ax = plt.subplots(figsize=(3.4, 2.6))
bot = np.zeros(len(L))
for part, lab in [("book", "bookTrip"), ("confirm", "confirmLeg x legs"), ("settle", "settle")]:
    v = np.array([gj[str(l)][part] * (l if part == "confirm" else 1) for l in L]) / 1000
    ax.bar(L, v, bottom=bot, label=lab); bot += v
ax.set_xlabel("Legs per trip"); ax.set_ylabel("Gas (thousands)"); ax.legend(frameon=False, fontsize=7)
fig.tight_layout(); fig.savefig(F/"fig_gas.pdf")
print("figs ok")
