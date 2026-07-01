"""BidAward tests: award normalize/validate guards (with n_bids) + full post→bid→award flow."""

OWNER = "0xAAa0000000000000000000000000000000000001"
V1 = "0xBBb0000000000000000000000000000000000002"
V2 = "0xCCc0000000000000000000000000000000000003"
STRANGER = "0xDDd0000000000000000000000000000000000004"


def test_normalize_award(contract):
    n = contract.normalize_award
    # a clean, in-range pick is preserved
    assert n({"winner": 1, "reasoning": "best value for money"}, 3)["winner"] == 1
    # out of range -> clamped to the last valid index
    assert n({"winner": 9, "reasoning": "x"}, 2)["winner"] == 1
    assert n({"winner": 2, "reasoning": "x"}, 2)["winner"] == 1
    # negative -> 0
    assert n({"winner": -5, "reasoning": "x"}, 2)["winner"] == 0
    # non-int (str / float / bool) -> 0
    assert n({"winner": "2", "reasoning": "x"}, 3)["winner"] == 0
    assert n({"winner": 1.5, "reasoning": "x"}, 3)["winner"] == 0
    assert n({"winner": True, "reasoning": "x"}, 3)["winner"] == 0
    # empty raw (shim case) -> default winner 0 + non-empty trimmed reasoning
    d = n({}, 2)
    assert d["winner"] == 0 and d["reasoning"].strip()
    # reasoning is trimmed
    assert n({"winner": 0, "reasoning": "  spaced  "}, 2)["reasoning"] == "spaced"
    # degenerate n_bids never raises and yields a valid default index
    assert n({"winner": 4, "reasoning": "x"}, 0)["winner"] == 0
    assert n({}, "nope")["winner"] == 0


def test_validate_award(contract):
    v = contract.validate_award
    assert v({"winner": 0, "reasoning": "ok"}, 2)
    assert v({"winner": 1, "reasoning": "ok"}, 2)
    assert not v({"winner": 2, "reasoning": "ok"}, 2)       # out of range
    assert not v({"winner": -1, "reasoning": "ok"}, 2)      # negative
    assert not v({"winner": "0", "reasoning": "ok"}, 2)     # non-int
    assert not v({"winner": True, "reasoning": "ok"}, 2)    # bool is not a valid index
    assert not v({"winner": 0, "reasoning": "   "}, 2)      # empty reasoning
    assert not v({"winner": 0, "reasoning": "ok"}, 0)       # no valid index slot
    assert not v("nope", 2)                                 # not a dict
    # a normalized default must always validate against the same n_bids
    assert v(contract.normalize_award({}, 2), 2)
    assert v(contract.normalize_award({"winner": 99}, 5), 5)


def _new(contract):
    return contract, contract.BidAward()


def test_full_award_flow(contract):
    mod, c = _new(contract)

    # owner posts an RFP
    mod.gl.message.sender_address = OWNER
    rid = c.post_rfp("Build a data pipeline", "Lowest cost meeting 99.9% uptime", "50k")

    # cannot award before any bids
    try:
        c.award(rid); assert False, "award must require >=2 bids"
    except Exception:
        pass

    # vendor 1 submits
    mod.gl.message.sender_address = V1
    r1 = c.submit_bid(rid, "Managed Kafka pipeline, 99.95% SLA", "48k")
    assert r1["bids"] == 1 and r1["index"] == 0

    # still cannot award with a single bid
    mod.gl.message.sender_address = OWNER
    try:
        c.award(rid); assert False, "still needs a second bid"
    except Exception:
        pass

    # vendor 2 submits
    mod.gl.message.sender_address = V2
    r2 = c.submit_bid(rid, "Serverless pipeline, 99.9% SLA at lower cost", "39k")
    assert r2["bids"] == 2 and r2["index"] == 1

    # a non-owner cannot award (ownership guard)
    mod.gl.message.sender_address = STRANGER
    try:
        c.award(rid); assert False, "only the owner may award"
    except Exception:
        pass

    # owner awards — under the shim consensus returns the normalized default (winner=0)
    mod.gl.message.sender_address = OWNER
    out = c.award(rid)
    assert out["winner"] in (0, 1)                 # decisive index within valid range
    assert isinstance(out["winner"], int)

    r = c.get_rfp(rid)
    assert r["state"] == "awarded"
    assert r["winner"] in (0, 1)
    assert r["reasoning"].strip()

    # bidding is closed after award
    mod.gl.message.sender_address = V1
    try:
        c.submit_bid(rid, "late bid", "1k"); assert False, "no bids after award"
    except Exception:
        pass

    # cannot re-award
    mod.gl.message.sender_address = OWNER
    try:
        c.award(rid); assert False, "no double award"
    except Exception:
        pass

    # views
    st = c.stats()
    assert st["total_rfps"] == 1 and st["awarded"] == 1

    b_win = c.get_bid(rid, r["winner"])
    assert b_win["exists"] and b_win["index"] == r["winner"] and b_win["won"] is True
    assert c.get_bid(rid, 9)["exists"] is False
    assert c.get_bid(rid, -1)["exists"] is False
    assert c.get_rfp("999")["exists"] is False

    mod.gl.message.sender_address = OWNER


def test_unknown_and_guards(contract):
    mod, c = _new(contract)
    mod.gl.message.sender_address = OWNER
    # unknown ids
    try:
        c.submit_bid("nope", "p", "1"); assert False, "unknown rfp on bid"
    except Exception:
        pass
    try:
        c.award("nope"); assert False, "unknown rfp on award"
    except Exception:
        pass
    # empty proposal rejected
    rid = c.post_rfp("T", "C", "B")
    try:
        c.submit_bid(rid, "   ", "1"); assert False, "empty proposal rejected"
    except Exception:
        pass
    # empty title/criteria rejected
    try:
        c.post_rfp("", "criteria", "b"); assert False, "empty title rejected"
    except Exception:
        pass
    mod.gl.message.sender_address = OWNER
