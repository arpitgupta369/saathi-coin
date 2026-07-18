"""Chainlink-style oracle plumbing for SAATHI Chain.

Decentralized data feeds: multiple independent operators report values,
the feed publishes the median once a quorum of fresh reports exists.
Consumers (stablecoin mint, RWA pricing, ATM) read via get_value() which
rejects missing or stale data — no feed, no state change.

Feeds used by the demo:
  POR:SINR       - audited bank reserve backing the SINR stablecoin (paise)
  NAV:<asset_id> - fair value per unit of an RWA asset (paise)
  FX:USDINR      - reference FX rate (paise per USD)
"""

from __future__ import annotations

import statistics
import time

REPORT_MAX_AGE = 3600.0   # individual operator report freshness


def init(chain, admin: str) -> None:
    chain.state["oracle"] = {"feeds": {}, "operators": set(), "admin": admin}
    chain.register("oracle_add_operator", h_add_operator)
    chain.register("oracle_create_feed", h_create_feed)
    chain.register("oracle_report", h_report)


def h_add_operator(chain, tx):
    o = chain.state["oracle"]
    if tx["from"] != o["admin"]:
        raise ValueError("only the oracle admin adds operators")
    o["operators"].add(tx["payload"]["addr"])
    return {"operator": tx["payload"]["addr"], "count": len(o["operators"])}


def h_create_feed(chain, tx):
    o = chain.state["oracle"]
    if tx["from"] != o["admin"]:
        raise ValueError("only the oracle admin creates feeds")
    p = tx["payload"]
    feed_id = p["feed_id"]
    if feed_id in o["feeds"]:
        raise ValueError(f"feed {feed_id} exists")
    o["feeds"][feed_id] = {
        "min_reporters": max(1, int(p.get("min_reporters", 3))),
        "reporters": {},
        "value": None,
        "ts": 0.0,
    }
    return {"feed_id": feed_id}


def h_report(chain, tx):
    o = chain.state["oracle"]
    if tx["from"] not in o["operators"]:
        raise ValueError("not an oracle operator")
    p = tx["payload"]
    feed = o["feeds"].get(p["feed_id"])
    if feed is None:
        raise ValueError(f"unknown feed {p['feed_id']}")
    value = p["value"]
    if not isinstance(value, int) or value < 0:
        raise ValueError("value must be a non-negative integer")
    now = time.time()
    feed["reporters"][tx["from"]] = {"value": value, "ts": now}
    fresh = [r["value"] for r in feed["reporters"].values()
             if now - r["ts"] <= REPORT_MAX_AGE]
    if len(fresh) >= feed["min_reporters"]:
        feed["value"] = int(statistics.median(fresh))
        feed["ts"] = now
    return {"feed": p["feed_id"], "fresh_reports": len(fresh),
            "published": feed["value"]}


def get_value(chain, feed_id: str, max_age: float) -> int:
    feed = chain.state.get("oracle", {}).get("feeds", {}).get(feed_id)
    if feed is None or feed["value"] is None:
        raise ValueError(f"oracle feed {feed_id} has no published value")
    if time.time() - feed["ts"] > max_age:
        raise ValueError(f"oracle feed {feed_id} is stale")
    return feed["value"]
