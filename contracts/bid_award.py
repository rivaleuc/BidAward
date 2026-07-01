# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
"""
BidAward — RFP procurement settled by GenLayer validator consensus.

A buyer posts an RFP (title + criteria + budget). Vendors submit competing
bids (proposal + price). When the owner calls `award`, every validator
independently reads the bids against the stated criteria and picks the single
bid that best meets them — the award is accepted only when validators agree on
the WINNING BID INDEX (comparative equivalence on the integer index), not on
the wording of the reasoning. The chosen index is the consensus output.

The decisive field is an integer index into the bid list. Picking the best bid
is qualitative judgement over natural-language proposals weighed against
free-text criteria — impossible to settle deterministically on an EVM, but
reproducible on-chain when validators must converge on the same index.
"""
import json
from genlayer import *

MAX_REASONING = 600


def normalize_award(raw, n_bids) -> dict:
    """Coerce a raw model verdict into a valid award; never raises.

    `winner` is clamped into the valid index range [0, n_bids-1] with a
    conservative default of 0; non-int / negative / out-of-range collapse to a
    safe index. `reasoning` is trimmed and bounded.
    """
    if not isinstance(raw, dict):
        raw = {}
    # number of bids must yield at least one valid index slot
    if isinstance(n_bids, bool) or not isinstance(n_bids, int):
        try:
            n = int(n_bids)
        except (TypeError, ValueError):
            n = 1
    else:
        n = n_bids
    if n < 1:
        n = 1

    winner = raw.get("winner", 0)
    if isinstance(winner, bool) or not isinstance(winner, int):
        winner = 0                      # non-int (incl. bool / str) -> default 0
    if winner < 0:
        winner = 0                      # negative -> 0
    elif winner > n - 1:
        winner = n - 1                  # out of range -> clamp to last valid index

    reasoning = raw.get("reasoning")
    if not isinstance(reasoning, str) or not reasoning.strip():
        reasoning = "no reasoning"
    return {"winner": winner, "reasoning": reasoning.strip()[:MAX_REASONING]}


def validate_award(data, n_bids) -> bool:
    """True only when `data` is a strict, in-range award for `n_bids` bids."""
    if not isinstance(data, dict):
        return False
    if isinstance(n_bids, bool) or not isinstance(n_bids, int) or n_bids < 1:
        return False
    w = data.get("winner")
    if isinstance(w, bool) or not isinstance(w, int):
        return False
    if w < 0 or w > n_bids - 1:
        return False
    r = data.get("reasoning")
    return isinstance(r, str) and bool(r.strip())


class BidAward(gl.Contract):
    rfps: TreeMap[str, str]
    rfp_count: u256
    awarded_count: u256

    def __init__(self):
        self.rfp_count = u256(0)
        self.awarded_count = u256(0)

    # -------------------------------------------------------------- post
    @gl.public.write
    def post_rfp(self, title: str, criteria: str, budget: str) -> str:
        title = str(title).strip()
        criteria = str(criteria).strip()
        budget = str(budget).strip()
        if not title or not criteria:
            raise Exception("title and criteria required")
        key = str(int(self.rfp_count))
        rec = {
            "owner": str(gl.message.sender_address),
            "title": title[:200],
            "criteria": criteria[:1000],
            "budget": budget[:100],
            "bids": [],
            "state": "open",            # open -> awarded
            "winner": -1,               # -1 until awarded
            "reasoning": "",
        }
        self.rfps[key] = json.dumps(rec)
        self.rfp_count += u256(1)
        return key

    # -------------------------------------------------------------- bid
    @gl.public.write
    def submit_bid(self, rfp_id: str, proposal: str, price: str) -> dict:
        rfp_id = str(rfp_id)
        if rfp_id not in self.rfps:
            raise Exception("unknown rfp")
        r = json.loads(self.rfps[rfp_id])
        if r["state"] == "awarded":
            raise Exception("rfp already awarded — bidding is closed")
        proposal = str(proposal).strip()
        price = str(price).strip()
        if not proposal:
            raise Exception("proposal text required")
        r["bids"].append({
            "vendor": str(gl.message.sender_address),
            "proposal": proposal[:1200],
            "price": price[:100],
        })
        self.rfps[rfp_id] = json.dumps(r)
        return {"rfp": rfp_id, "bids": len(r["bids"]), "index": len(r["bids"]) - 1}

    # -------------------------------------------------------------- award
    @gl.public.write
    def award(self, rfp_id: str) -> dict:
        """Owner-only. Consensus selects the winning bid index against criteria."""
        rfp_id = str(rfp_id)
        if rfp_id not in self.rfps:
            raise Exception("unknown rfp")
        r = json.loads(self.rfps[rfp_id])
        if str(gl.message.sender_address) != r["owner"]:
            raise Exception("only the RFP owner may award")
        if r["state"] == "awarded":
            raise Exception("rfp already awarded")
        if len(r["bids"]) < 2:
            raise Exception("need at least two bids to award")

        decision = self._award(r["title"], r["criteria"], r["budget"], r["bids"])
        r["winner"] = decision["winner"]
        r["reasoning"] = decision["reasoning"]
        r["state"] = "awarded"
        self.rfps[rfp_id] = json.dumps(r)
        self.awarded_count += u256(1)
        return {"rfp": rfp_id, "winner": decision["winner"], "reasoning": decision["reasoning"]}

    def _award(self, title: str, criteria: str, budget: str, bids) -> dict:
        n = len(bids)
        listing = "\n".join(
            f"[{i}] price={b['price']} :: {b['proposal']}" for i, b in enumerate(bids)
        )

        def do_award() -> str:
            prompt = f"""You are an impartial procurement officer evaluating bids for an RFP.

RFP: {title}
BUDGET: {budget}
CRITERIA: {criteria}

BIDS (index :: price :: proposal):
{listing}

Choose the SINGLE bid that best satisfies the criteria, weighing fit against price.
Pick exactly one winning index in the range 0..{n - 1}.
Reply ONLY JSON: {{"winner":<int 0-{n - 1}>,"reasoning":"<short justification>"}}"""
            raw = gl.nondet.exec_prompt(prompt, response_format="json")
            if not isinstance(raw, dict):
                try:
                    raw = json.loads(str(raw))
                except Exception:
                    raw = {}
            return json.dumps(normalize_award(raw, n))

        result = gl.eq_principle.prompt_comparative(
            do_award,
            principle="The winning bid index must be identical across validators; the reasoning wording may differ.",
        )
        data = json.loads(result) if isinstance(result, str) else result
        if not validate_award(data, n):
            data = normalize_award(data if isinstance(data, dict) else {}, n)
        return data

    # -------------------------------------------------------------- views
    @gl.public.view
    def get_rfp(self, rfp_id: str) -> dict:
        rfp_id = str(rfp_id)
        if rfp_id not in self.rfps:
            return {"exists": False}
        r = json.loads(self.rfps[rfp_id])
        r["exists"] = True
        r["bid_count"] = len(r["bids"])
        return r

    @gl.public.view
    def get_bid(self, rfp_id: str, idx: int) -> dict:
        rfp_id = str(rfp_id)
        if rfp_id not in self.rfps:
            return {"exists": False}
        r = json.loads(self.rfps[rfp_id])
        try:
            i = int(idx)
        except (TypeError, ValueError):
            return {"exists": False}
        if i < 0 or i >= len(r["bids"]):
            return {"exists": False}
        b = dict(r["bids"][i])
        b["exists"] = True
        b["index"] = i
        b["won"] = (r["state"] == "awarded" and r["winner"] == i)
        return b

    @gl.public.view
    def stats(self) -> dict:
        return {"total_rfps": int(self.rfp_count), "awarded": int(self.awarded_count)}
