"""Measure gas of MaaSSettlement on an in-process EVM and check conformance with the Python model."""
import json, sys, random
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from maas.evm import deploy, gas
from maas.settlement import PyMaaSSettlement

OUT = Path(__file__).resolve().parents[1] / "results"
OUT.mkdir(exist_ok=True)


def main(n_conf=200, seed=7):
    w3, c, a = deploy()
    reg, ops, trs = a["regulator"], a["operators"], a["travellers"]
    py = PyMaaSSettlement(reg, a["platform"], 100, 2000)
    res = {"deploy_gas": a["deploy_gas"], "by_legs": {}}
    for o in ops:
        gas(w3, c.functions.registerOperator(o), reg); py.register_operator(reg, o)
        gas(w3, c.functions.credit(o, 10_000_000), reg); py.credit(reg, o, 10_000_000)
        gas(w3, c.functions.postBond(5_000_000), o); py.post_bond(o, 5_000_000)
    for t in trs:
        gas(w3, c.functions.credit(t, 100_000_000), reg); py.credit(reg, t, 100_000_000)
    rng = random.Random(seed)
    rows = []
    for k in range(n_conf):
        tid = k.to_bytes(32, "big")
        nl = rng.randint(1, 4)
        legs_ops = [rng.choice(ops) for _ in range(nl)]
        amts = [rng.randint(100, 3000) for _ in range(nl)]   # fils
        trav = rng.choice(trs)
        now = w3.eth.get_block("latest")["timestamp"]
        fails = [rng.random() < 0.15 for _ in range(nl)]
        deadline = now - 1 if any(fails) else now + 10_000
        g_book = gas(w3, c.functions.bookTrip(tid, legs_ops, amts, deadline), trav)
        py.book_trip(trav, tid, legs_ops, amts, deadline)
        g_conf = []
        for i, (o, f) in enumerate(zip(legs_ops, fails)):
            if not f:
                g_conf.append(gas(w3, c.functions.confirmLeg(tid, i), o)); py.confirm_leg(o, tid, i)
        g_set = gas(w3, c.functions.settle(tid), trav)
        py.settle(trav, tid, w3.eth.get_block("latest")["timestamp"])
        rows.append(dict(legs=nl, failed=sum(fails), book=g_book, confirm=g_conf, settle=g_set))
    # conformance
    accts = ops + trs + [a["platform"]]
    mism = sum(c.functions.balance(x).call() != py.balance.get(x, 0) for x in accts)
    mism += sum(c.functions.bond(x).call() != py.bond.get(x, 0) for x in ops)
    head_ok = c.functions.auditHead().call() == py.audit_head
    len_ok = c.functions.auditLength().call() == py.audit_length
    res["conformance"] = dict(trips=n_conf, balance_mismatches=int(mism), audit_head_equal=bool(head_ok),
                              audit_length_equal=bool(len_ok), audit_length=py.audit_length)
    import statistics as st
    for nl in range(1, 5):
        ok = [r for r in rows if r["legs"] == nl and r["failed"] == 0]
        if not ok:
            continue
        book = st.mean(r["book"] for r in ok); conf = st.mean(x for r in ok for x in r["confirm"])
        sett = st.mean(r["settle"] for r in ok)
        res["by_legs"][nl] = dict(n=len(ok), book=book, confirm=conf, settle=sett, total=book + nl * conf + sett)
    fl = [r for r in rows if r["failed"] > 0]
    res["failed_trip_settle_mean"] = st.mean(r["settle"] for r in fl) if fl else None
    # linear fit for simulator gas model
    import numpy as np
    L = np.array([r["legs"] for r in rows if r["failed"] == 0])
    B = np.array([r["book"] for r in rows if r["failed"] == 0]); S = np.array([r["settle"] for r in rows if r["failed"] == 0])
    bb = np.polyfit(L, B, 1); sb = np.polyfit(L, S, 1)
    res["gas_model"] = dict(book_base=float(bb[1]), book_per_leg=float(bb[0]),
                            confirm=float(np.mean([x for r in rows for x in r["confirm"]])),
                            settle_base=float(sb[1]), settle_per_leg=float(sb[0]))
    (OUT / "gas.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
