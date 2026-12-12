"""Faithful Python model of contracts/MaaSSettlement.sol and a clearing-house baseline."""
from __future__ import annotations
from dataclasses import dataclass, field
from eth_abi import encode
from eth_utils import keccak

A_CREDIT, A_BOND, A_BOOK, A_CONFIRM, A_PAY, A_REFUND, A_PENALTY, A_WITHDRAW = range(1, 9)
ZERO32 = b"\x00" * 32


class Revert(Exception):
    pass


@dataclass
class PyMaaSSettlement:
    regulator: str
    platform: str
    fee_bps: int
    penalty_bps: int
    is_operator: dict = field(default_factory=dict)
    balance: dict = field(default_factory=dict)
    bond: dict = field(default_factory=dict)
    trips: dict = field(default_factory=dict)
    audit_head: bytes = ZERO32
    audit_length: int = 0

    def _audit(self, tid: bytes, action: int, who: str, x: int):
        self.audit_head = keccak(encode(["bytes32", "bytes32", "uint8", "address", "uint256"],
                                        [self.audit_head, tid, action, who, x]))
        self.audit_length += 1

    def register_operator(self, sender, op):
        if sender != self.regulator:
            raise Revert("NotRegulator")
        self.is_operator[op] = True

    def credit(self, sender, acct, amt):
        if sender != self.regulator:
            raise Revert("NotRegulator")
        self.balance[acct] = self.balance.get(acct, 0) + amt
        self._audit(ZERO32, A_CREDIT, acct, amt)

    def post_bond(self, sender, amt):
        if not self.is_operator.get(sender):
            raise Revert("NotOperator")
        if self.balance.get(sender, 0) < amt:
            raise Revert("Insufficient")
        self.balance[sender] -= amt
        self.bond[sender] = self.bond.get(sender, 0) + amt
        self._audit(ZERO32, A_BOND, sender, amt)

    def book_trip(self, sender, tid: bytes, ops, amounts, deadline):
        n = len(ops)
        if n == 0 or n > 8 or n != len(amounts):
            raise Revert("BadLegs")
        if tid in self.trips:
            raise Revert("BadTrip")
        for o in ops:
            if not self.is_operator.get(o):
                raise Revert("NotOperator")
        total = sum(amounts)
        if self.balance.get(sender, 0) < total:
            raise Revert("Insufficient")
        self.balance[sender] -= total
        self.trips[tid] = dict(traveller=sender, state=1, deadline=deadline,
                               legs=[[o, a, False] for o, a in zip(ops, amounts)], n_conf=0, total=total)
        self._audit(tid, A_BOOK, sender, total)

    def confirm_leg(self, sender, tid, i):
        t = self.trips.get(tid)
        if t is None or t["state"] != 1 or i >= len(t["legs"]):
            raise Revert("BadTrip")
        leg = t["legs"][i]
        if leg[0] != sender or leg[2]:
            raise Revert("NotOperator")
        leg[2] = True
        t["n_conf"] += 1
        self._audit(tid, A_CONFIRM, sender, i)

    def settle(self, sender, tid, now):
        t = self.trips.get(tid)
        if t is None or t["state"] != 1:
            raise Revert("BadTrip")
        if t["n_conf"] < len(t["legs"]) and now <= t["deadline"]:
            raise Revert("NotSettleable")
        t["state"] = 2
        trav = t["traveller"]
        fees = 0
        for op, amt, conf in t["legs"]:
            if conf:
                fee = amt * self.fee_bps // 10_000
                self.balance[op] = self.balance.get(op, 0) + amt - fee
                fees += fee
                self._audit(tid, A_PAY, op, amt)
            else:
                pen = min(amt * self.penalty_bps // 10_000, self.bond.get(op, 0))
                self.bond[op] = self.bond.get(op, 0) - pen
                self.balance[trav] = self.balance.get(trav, 0) + amt + pen
                self._audit(tid, A_REFUND, trav, amt)
                if pen > 0:
                    self._audit(tid, A_PENALTY, op, pen)
        if fees:
            self.balance[self.platform] = self.balance.get(self.platform, 0) + fees

    def withdraw(self, sender, amt):
        if self.balance.get(sender, 0) < amt:
            raise Revert("Insufficient")
        self.balance[sender] -= amt
        self._audit(ZERO32, A_WITHDRAW, sender, amt)

    def total_value(self):
        return sum(self.balance.values()) + sum(self.bond.values()) + sum(
            t["total"] for t in self.trips.values() if t["state"] == 1)


def verify_audit_chain(events, head):
    """Recompute the hash chain from an off-chain event log; returns True if it matches head."""
    h = ZERO32
    for tid, action, who, x in events:
        h = keccak(encode(["bytes32", "bytes32", "uint8", "address", "uint256"], [h, tid, action, who, x]))
    return h == head
