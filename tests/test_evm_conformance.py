import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pytest


@pytest.mark.slow
def test_evm_matches_python_model(tmp_path, monkeypatch):
    import gas_benchmark
    monkeypatch.setattr(gas_benchmark, "OUT", tmp_path)
    gas_benchmark.main(n_conf=40)
    r = json.loads((tmp_path / "gas.json").read_text())["conformance"]
    assert r["balance_mismatches"] == 0 and r["audit_head_equal"] and r["audit_length_equal"]
