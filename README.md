# BidAward

**RFP procurement where validators reach consensus on which submitted bid best meets the stated criteria.**

[![GenLayer](https://img.shields.io/badge/GenLayer-Bradbury-ff4d6d)](https://genlayer.com) [![chainId](https://img.shields.io/badge/chainId-4221-4dd0e1)](https://docs.genlayer.com) [![contract](https://img.shields.io/badge/contract-Python%20GenVM-8a63d2)](https://docs.genlayer.com) [![tests](https://img.shields.io/badge/tests-4%2F4%20passing-3fb950)](tests) [![License](https://img.shields.io/badge/license-MIT-2dd4bf)](LICENSE)

A buyer posts an **RFP** (title + criteria + budget). Vendors submit competing **bids** (proposal + price).
When the owner calls `award`, every validator independently reads the bids against the stated criteria and
selects the single bid that best meets them — the award is accepted only when validators agree on the
**winning bid index** (comparative equivalence on the integer index), not on the wording of the reasoning.
The chosen index is the consensus output.

- **Network:** GenLayer Bradbury (chain `4221`)
- **Contract address:** `0x3E9091E409Da2e4b5C6e68E1edb08d6e17F15943`
- **Explorer:** https://explorer-bradbury.genlayer.com/contract/0x3E9091E409Da2e4b5C6e68E1edb08d6e17F15943

---

## Why GenLayer is essential

Choosing the best bid for an RFP is qualitative judgement over natural-language proposals weighed against
free-text criteria and a budget — there is no arithmetic formula a deterministic EVM could run to decide it.
GenLayer has every validator read the *same* bids and the *same* criteria with an LLM and accept a result
only when they **agree on the winning index**, turning a subjective procurement decision into a reproducible,
tamper-evident on-chain outcome. No oracle, no trusted off-chain scorer, no single point of manipulation.

## Workflow

| Step | Method | What happens |
| --- | --- | --- |
| Post | `post_rfp(title, criteria, budget)` | Buyer opens an RFP; returns its id. State `open`, `winner = -1`. |
| Bid | `submit_bid(rfp_id, proposal, price)` | Any vendor appends a bid `{vendor, proposal, price}`; rejected once awarded. |
| Award | `award(rfp_id)` | **Owner-only**, needs `>= 2` bids. Consensus picks the winning bid index vs. criteria. |
| Read | `get_rfp(id)` / `get_bid(id, idx)` / `stats()` | RFP record, a single bid (with `won` flag), and global counters. |

## Correctness check

`award` wraps the local `do_award` in **`gl.eq_principle.prompt_comparative`** with the principle
*"the winning bid index must be identical across validators; the reasoning wording may differ."* This is the
crux: validators must converge on the **decisive integer index**, so a validator that returns a *different*
winning bid (a genuinely wrong award) breaks equivalence and is rejected — while harmless divergence in the
free-text `reasoning` is tolerated. Determinism is guarded end-to-end by `normalize_award`, which clamps the
index into the valid range `[0, len(bids)-1]` with a conservative default of `0` (non-int / negative /
out-of-range all collapse to a safe index) and trims the reasoning, and by `validate_award`, which enforces
an in-range integer index and a non-empty reasoning. `normalize_award({}, n)` never raises, so the contract
stays safe even when the model returns nothing. On-chain guards enforce ownership, the `open → awarded` state
machine, the two-bid minimum, and closed bidding after award.

## Architecture

This project is **contract-only — no frontend**.

```
BidAward/
├── contracts/bid_award.py   ← GenLayer Intelligent Contract (RFP + bids + consensus award on winning index)
└── tests/                   ← pytest: normalize/validate guards + full post → bid → award flow
```

## Tests

```bash
python3 -m venv .venv && .venv/bin/pip install pytest -q
.venv/bin/python -m pytest tests -q
```

Covers `normalize_award` / `validate_award` on good and adversarial inputs (out-of-range → clamped,
negative → 0, non-int → 0, degenerate `n_bids`), plus a full **post → bid ×2 → award** integration run that
asserts the ownership guard, the two-bid minimum, the `open → awarded` transition, closed bidding after award,
and that the finalized winning index lands within the valid range `[0, len(bids)-1]`.

## Deploy

```bash
genlayer deploy --contract contracts/bid_award.py
```

After deployment, replace the `0x3E9091E409Da2e4b5C6e68E1edb08d6e17F15943` placeholders (here and in `.env.example`) with the deployed
contract address.
