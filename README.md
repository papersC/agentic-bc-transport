# Agentic MaaS with atomic on-chain settlement (Dubai case)

Code and manuscript source for the paper

> K. Almi'ani, **"Agentic Mobility-as-a-Service with Atomic On-Chain Settlement: An Agent-Based Evaluation for Dubai"**.
> Prepared for submission to *Transportation Research Part C: Emerging Technologies* (Elsevier). Not yet published.

- Code: <https://github.com/papersC/agentic-bc-transport>
- Paper: [`paper/main.pdf`](paper/main.pdf) (LaTeX source in `paper/main.tex`, references in `paper/references.bib`, highlights in `paper/highlights.txt`)
- Author: Khaled Almi'ani, Faculty of Computer Information Science, Higher Colleges of Technology, Fujairah, UAE (kalmiani@hct.ac.ae)

## What is here
| Path | Content |
|---|---|
| `contracts/MaaSSettlement.sol` | Solidity 0.8.24 escrow contract: `bookTrip`, `confirmLeg`, atomic `settle` (pay / refund / bond penalty), keccak256 audit hash chain |
| `src/maas/settlement.py` | Line-by-line Python model of the contract (used inside the simulator) |
| `src/maas/evm.py` | Compiles and deploys the contract on an in-process EVM (eth-tester / py-evm) |
| `src/maas/sim.py` | Agent-based model: 12-zone stylised Dubai network, metro / bus / taxi / e-scooter / abra, traveller and operator agents, negotiation, capacity, congestion, failures, clearing-house vs on-chain settlement |
| `src/maas/llm_policy.py` | OPTIONAL LLM traveller policy (local OpenAI-compatible endpoint only). **Not used in any reported result.** |
| `scripts/gas_benchmark.py` | Gas per operation and EVM-vs-Python conformance on 200 random trips → `results/gas.json` |
| `scripts/run_experiments.py` | E1 (4 conditions x 20 seeds), E2 demand, E3 negotiation/price cap, E4 failures → `results/*.csv, *.json` |
| `scripts/make_figures.py`, `scripts/make_tables.py` | Figures (`figures/`) and LaTeX tables (`paper/tables/`) |
| `paper/` | Manuscript source, compiled PDF, figures and generated LaTeX tables |
| `tests/` | Conservation, refund/penalty, access control, determinism, EVM conformance |

Conditions: **B0** posted fares + first-come-first-served + clearing house; **B1** posted fares + full-information central broker + clearing house; **A1** agentic negotiation + clearing house; **P** agentic negotiation + on-chain atomic settlement. All conditions share common random numbers per seed.

## Reproduce
```bash
./reproduce.sh            # creates .venv, installs pinned requirements, runs tests, gas benchmark, experiments, figures
```
`reproduce.sh` also regenerates `paper/tables/*.tex` and copies the figures into `paper/figures/`.
To rebuild the paper: `cd paper && pdflatex main && bibtex main && pdflatex main && pdflatex main`.
Python 3.11+ (tested with 3.13). solc 0.8.24 is downloaded automatically by `py-solc-x`. Full run ≈ 10–15 min on a laptop. Network access is needed only to install packages and download solc; no paid API is ever called.

## Important caveats
All network geometry, capacities, demand, values of time, fares, failure rates and clearing-house parameters are **illustrative** and not calibrated to RTA data. Results describe mechanisms in a stylised model, not forecasts for Dubai. The contract is unaudited and for research only.

## License
MIT (see `LICENSE`).
