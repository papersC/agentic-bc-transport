import sys, random
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pytest
from maas.settlement import PyMaaSSettlement, Revert

REG, PLAT, T = "0x" + "11" * 20, "0x" + "22" * 20, "0x" + "33" * 20
OPS = ["0x" + f"{i:02x}" * 20 for i in range(0x40, 0x45)]


def setup():
    c = PyMaaSSettlement(REG, PLAT, 100, 2000)
    for o in OPS:
        c.register_operator(REG, o); c.credit(REG, o, 10_000); c.post_bond(o, 5_000)
    c.credit(REG, T, 10_000_000)
    return c


def test_conservation_random():
    c = setup(); v0 = c.total_value(); rng = random.Random(1)
    for k in range(300):
        tid = k.to_bytes(32, "big"); n = rng.randint(1, 4)
        ops = [rng.choice(OPS) for _ in range(n)]; am = [rng.randint(100, 900) for _ in range(n)]
        c.book_trip(T, tid, ops, am, deadline=10)
        for i, o in enumerate(ops):
            if rng.random() > 0.1:
                c.confirm_leg(o, tid, i)
        c.settle(T, tid, now=11)
        assert c.total_value() == v0


def test_atomic_refund_and_penalty():
    c = setup(); tid = b"\x01" * 32
    c.book_trip(T, tid, OPS[:2], [1000, 500], deadline=5)
    c.confirm_leg(OPS[0], tid, 0)
    with pytest.raises(Revert):
        c.settle(T, tid, now=5)         # not all confirmed, deadline not passed
    before = c.balance[T]
    c.settle(T, tid, now=6)
    assert c.balance[T] == before + 500 + 100  # refund + 20% penalty
    assert c.balance[OPS[0]] == 5_000 + 990    # 1% platform fee
    with pytest.raises(Revert):
        c.settle(T, tid, now=7)         # no double settlement


def test_access_control():
    c = setup()
    with pytest.raises(Revert):
        c.credit(T, T, 1)
    tid = b"\x02" * 32
    c.book_trip(T, tid, [OPS[0]], [100], deadline=5)
    with pytest.raises(Revert):
        c.confirm_leg(OPS[1], tid, 0)   # wrong operator
    with pytest.raises(Revert):
        c.book_trip(T, b"\x03" * 32, ["0x" + "99" * 20], [1], 5)   # unregistered operator
