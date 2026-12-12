"""Write LaTeX tables from results/ into paper/tables/ (relative to the repository root)."""
import json
from pathlib import Path
import pandas as pd, numpy as np
from scipy import stats
R = Path(__file__).resolve().parents[1] / "results"
T = Path(__file__).resolve().parents[1] / "paper" / "tables"; T.mkdir(parents=True, exist_ok=True)
s = json.loads((R / "e1_summary.json").read_text())["summary"]
def f(c, k, d=2, scale=1.0):
    m, h = s[c][k]; return f"{m*scale:.{d}f} $\\pm$ {h*scale:.{d}f}"
rows = [("MaaS share of trips (\\%)", "maas_share", 1, 100), ("Multimodal share of MaaS trips (\\%)", "multimodal_share", 1, 100),
        ("Mean fare paid (AED)", "mean_fare", 2, 1), ("Consumer surplus per trip (AED)", "cs_per_trip", 2, 1),
        ("Operator revenue, 4 h (k AED)", "revenue", 2, 1e-3), ("Operator profit, 4 h (k AED)", "op_profit", 2, 1e-3),
        ("Welfare per trip (AED)", "welfare_per_trip", 2, 1), ("Metro as main mode (\\%)", "main_metro", 1, 100),
        ("Bus as main mode (\\%)", "main_bus", 1, 100), ("Taxi only (\\%)", "main_taxi", 1, 100),
        ("Negotiation rounds per agreement", "mean_rounds", 3, 1), ("Messages per trip request", "msgs_per_trip", 2, 1)]
L = ["\\begin{tabular}{lcccc}", "\\toprule", "Metric & B0 & B1 & A1 & P \\\\", "\\midrule"]
for lab, k, d, sc in rows:
    L.append(lab + " & " + " & ".join(f(c, k, d, sc) for c in ["B0", "B1", "A1", "P"]) + " \\\\")
L += ["\\bottomrule", "\\end{tabular}"]
(T / "tab_main.tex").write_text("\n".join(L))
rows2 = [("Leg failures per run", "failures", 1, 1), ("Refunded fares per run (AED)", None, 0, 1),
         ("Mean refund latency (h)", "refund_latency_h", 2, 1), ("Mean revenue finality (h)", "finality_h", 3, 1),
         ("Funds in transit (AED$\\cdot$h per trip)", "float_aed_h_per_trip", 2, 1),
         ("Record mismatches per run", "mismatches", 1, 1), ("Gas per settled trip ($10^3$)", "gas_per_trip", 1, 1e-3)]
e1 = pd.read_csv(R / "e1_main.csv")
def ci(x):
    x = np.asarray(x, float); return x.mean(), stats.t.ppf(.975, len(x)-1)*x.std(ddof=1)/np.sqrt(len(x))
L = ["\\begin{tabular}{lcccc}", "\\toprule", "Metric & B0 & B1 & A1 & P \\\\", "\\midrule"]
for lab, k, d, sc in rows2:
    if k is None:
        cells = []
        for c in ["B0", "B1", "A1", "P"]:
            m, h = ci(e1[e1.condition == c]["refund_aed"]); cells.append(f"{m:.0f} $\\pm$ {h:.0f}")
        L.append(lab + " & " + " & ".join(cells) + " \\\\"); continue
    L.append(lab + " & " + " & ".join(f(c, k, d, sc) for c in ["B0", "B1", "A1", "P"]) + " \\\\")
L += ["\\bottomrule", "\\end{tabular}"]
(T / "tab_settle.tex").write_text("\n".join(L))
g = json.loads((R / "gas.json").read_text())
L = ["\\begin{tabular}{lrrrrr}", "\\toprule", "Legs & $n$ & bookTrip & confirmLeg (each) & settle & Total \\\\", "\\midrule"]
for k, v in g["by_legs"].items():
    L.append(f"{k} & {v['n']} & {v['book']:,.0f} & {v['confirm']:,.0f} & {v['settle']:,.0f} & {v['total']:,.0f} \\\\")
L += ["\\bottomrule", "\\end{tabular}"]
(T / "tab_gas.tex").write_text("\n".join(L).replace(",", "{,}"))
# E3 grid
e3 = pd.read_csv(R / "e3_negotiation.csv")
piv = e3.groupby(["rounds", "price_cap_mult"])[["maas_share", "welfare_per_trip", "op_profit"]].mean().reset_index()
L = ["\\begin{tabular}{rrccc}", "\\toprule", "$R$ & Cap & MaaS share (\\%) & Welfare/trip (AED) & Op.\\ profit (k AED) \\\\", "\\midrule"]
for _, r in piv.iterrows():
    L.append(f"{int(r.rounds)} & {r.price_cap_mult:.2f} & {100*r.maas_share:.1f} & {r.welfare_per_trip:.2f} & {r.op_profit/1000:.2f} \\\\")
L += ["\\bottomrule", "\\end{tabular}"]
(T / "tab_neg.tex").write_text("\n".join(L))
e2 = pd.read_csv(R / "e2_demand.csv")
p2 = e2.groupby(["demand_mult", "condition"])[["maas_share", "welfare_per_trip"]].mean().unstack()
(R / "e2_pivot.csv").write_text(p2.to_csv())
e4 = pd.read_csv(R / "e4_failure.csv")
(R / "e4_pivot.csv").write_text(e4.groupby(["fail_scale", "condition"])[["failures", "refund_latency_h", "float_aed_h_per_trip", "cs_per_trip", "mismatches"]].mean().to_csv())
print("tables ok")
