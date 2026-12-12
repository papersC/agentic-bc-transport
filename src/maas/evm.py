"""Compile and deploy MaaSSettlement.sol on an in-process EVM (eth-tester / py-evm)."""
from __future__ import annotations
from pathlib import Path
import solcx
from web3 import Web3, EthereumTesterProvider

SOLC = "0.8.24"
SRC = Path(__file__).resolve().parents[2] / "contracts" / "MaaSSettlement.sol"


def compile_contract():
    solcx.install_solc(SOLC)
    out = solcx.compile_files([str(SRC)], output_values=["abi", "bin"], solc_version=SOLC,
                              optimize=True, optimize_runs=200)
    key = [k for k in out if k.endswith(":MaaSSettlement")][0]
    return out[key]["abi"], out[key]["bin"]


def deploy(fee_bps=100, penalty_bps=2000, n_operators=5):
    w3 = Web3(EthereumTesterProvider())
    accts = w3.eth.accounts
    abi, bytecode = compile_contract()
    reg, platform = accts[0], accts[1]
    ops = accts[2:2 + n_operators]
    travellers = accts[2 + n_operators:]
    C = w3.eth.contract(abi=abi, bytecode=bytecode)
    tx = C.constructor(platform, fee_bps, penalty_bps).transact({"from": reg})
    rcpt = w3.eth.wait_for_transaction_receipt(tx)
    c = w3.eth.contract(address=rcpt.contractAddress, abi=abi)
    return w3, c, dict(regulator=reg, platform=platform, operators=ops, travellers=travellers,
                       deploy_gas=rcpt.gasUsed)


def gas(w3, fn, sender):
    tx = fn.transact({"from": sender})
    return w3.eth.wait_for_transaction_receipt(tx).gasUsed
