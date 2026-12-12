import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from maas.sim import Params, run, metro_path


def test_metro_paths():
    assert metro_path(9, 10) is not None and metro_path(11, 9) is not None


def test_deterministic_and_crn():
    p = Params(n_trips=800)
    a, b = run(p, 3, "P"), run(p, 3, "P")
    assert a == b
    assert run(p, 3, "B0")["n"] == a["n"]


def test_settlement_only_changes_settlement_metrics():
    p = Params(n_trips=800)
    a, b = run(p, 4, "A1"), run(p, 4, "P")
    for k in ["maas_share", "cs_per_trip", "revenue"]:
        assert a[k] == b[k]
    assert b["finality_h"] < a["finality_h"] and b["mismatches"] == 0
