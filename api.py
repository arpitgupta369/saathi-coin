"""HTTP API + console host for SAATHI Chain.

Run:  python api.py serve [port]
Demo custody model: the server holds the named wallets and signs on their
behalf (same harness pattern as the other prototypes on this machine).
"""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import crowdsale
import exchange
import fraud
import issuance
import network
import tokens

PORT = 8895
HERE = Path(__file__).parent
LOCK = threading.Lock()
NET = None
DEMO_RAN = False


def boot():
    global NET
    NET = network.build_network()


def wallet_rows():
    chain = NET["chain"]
    rows = []
    for name, w in NET["wallets"].items():
        rows.append({
            "name": name,
            "address": w.address,
            "saathi": tokens.bal(chain, "SAATHI", w.address),
            "sinr": tokens.bal(chain, "SINR", w.address),
            "solar": tokens.bal(chain, "RWA:SOLAR-A", w.address),
            "kyc": tokens.kyc_of(chain, w.address)["level"],
            "risk": chain.state["fraud"]["risk"].get(w.address, 0),
            "frozen": w.address in chain.state["frozen"],
        })
    return rows


def overview():
    chain = NET["chain"]
    atm = chain.state["atm"]
    return {
        "height": chain.height,
        "supply_saathi": chain.state["supply"]["SAATHI"],
        "supply_sinr": chain.state["supply"]["SINR"],
        "atm": {
            "pool_sinr": atm["pool_sinr"],
            "capacity": atm["capacity"],
            "fee_bps": tokens.atm_fee_bps(chain),
            "fees_earned": atm["fees_earned"],
            "inventory": atm["inventory"],
        },
        "insurance_fund": chain.state["insurance"]["fund_sinr"],
        "sale_raised": chain.state["sale"]["raised_sinr"],
        "validators": len(chain.validators),
        "alerts": len(chain.state["fraud"]["alerts"]),
        "frozen": len(chain.state["frozen"]),
        "demo_ran": DEMO_RAN,
    }


def sale_view():
    chain = NET["chain"]
    rounds = {}
    for rid, rnd in chain.state["sale"]["rounds"].items():
        rounds[rid] = {k: rnd[k] for k in ("price_paise", "cap", "sold")}
    allocs = []
    for buyer, per_round in chain.state["sale"]["allocations"].items():
        name = next((n for n, w in NET["wallets"].items() if w.address == buyer), buyer)
        for rid, a in per_round.items():
            rnd = chain.state["sale"]["rounds"][rid]
            allocs.append({"buyer": name, "round": rid, "total": a["total"],
                           "claimed": a["claimed"],
                           "vested": crowdsale.vested_now(rnd, a)})
    return {"rounds": rounds, "allocations": allocs,
            "raised_sinr": chain.state["sale"]["raised_sinr"]}


def oracle_view():
    feeds = {}
    for fid, f in NET["chain"].state["oracle"]["feeds"].items():
        feeds[fid] = {"value": f["value"], "ts": f["ts"],
                      "reporters": len(f["reporters"]),
                      "min_reporters": f["min_reporters"]}
    return feeds


def alerts_view():
    chain = NET["chain"]
    f = chain.state["fraud"]
    names = {w.address: n for n, w in NET["wallets"].items()}
    alerts = []
    for a in reversed(f["alerts"][-50:]):
        alerts.append({**a, "who": names.get(a["addr"], a["addr"][:14])})
    return {"alerts": alerts,
            "blacklist": [names.get(a, a[:14]) for a in f["blacklist"]],
            "frozen": [names.get(a, a[:14]) for a in chain.state["frozen"]]}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, default=list).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        with LOCK:
            if self.path in ("/", "/console"):
                body = (HERE / "console.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/api/overview":
                self._json(overview())
            elif self.path == "/api/wallets":
                self._json(wallet_rows())
            elif self.path == "/api/assets":
                chain = NET["chain"]
                out = {}
                for aid, a in chain.state["rwa"].items():
                    out[aid] = {"name": a["name"], "society": a["society"],
                                "total_units": a["total_units"],
                                "nav_feed": a["nav_feed"],
                                "allowlist_size": len(a["allowlist"])}
                self._json(out)
            elif self.path == "/api/alerts":
                self._json(alerts_view())
            elif self.path == "/api/sale":
                self._json(sale_view())
            elif self.path == "/api/oracle":
                self._json(oracle_view())
            elif self.path == "/api/log":
                self._json(NET["log"][-80:])
            elif self.path == "/api/transparency":
                self._json(issuance.transparency(NET["chain"]))
            elif self.path == "/api/dex":
                chain = NET["chain"]
                names = {w.address: n for n, w in NET["wallets"].items()}
                trades = [{**t, "buyer": names.get(t["buyer"], "?"),
                           "seller": names.get(t["seller"], "?")}
                          for t in chain.state["dex"]["trades"][-12:]]
                self._json({"book": exchange.book_view(chain, "SAATHI/SINR"),
                            "trades": trades,
                            "vol24": exchange.volume_24h(chain, "SAATHI/SINR")})
            elif self.path == "/api/market":
                self._json(NET["chain"].state.get("market_sim", {}))
            else:
                self._json({"err": "not found"}, 404)

    def do_POST(self):
        global DEMO_RAN
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            req = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            return self._json({"ok": False, "err": "bad json"}, 400)
        with LOCK:
            if self.path == "/api/scenario":
                if DEMO_RAN:
                    return self._json({"ok": False, "err": "demo already ran"})
                network.run_demo(NET)
                DEMO_RAN = True
                return self._json({"ok": True, "log": NET["log"][-40:]})
            if self.path == "/api/bench":
                return self._json({"ok": True, **network.bench(NET, int(req.get("n", 1000)))})
            if self.path == "/api/issue":
                amount = int(req.get("amount", 10_00_000 * 100))
                ap = network.addr(NET, "exchange_a")
                network.send(NET, "sinr_issuer", "fiat_deposit",
                             {"ap": ap, "amount": amount})
                network.attest_reserve(NET)
                res = network.send(NET, "exchange_a", "ap_issue", {"amount": amount})
                network.log(NET, "exchange_a", f"AP deposit+issue {amount} paise", res)
                return self._json(res)
            if self.path == "/api/redeem":
                amount = int(req.get("amount", 6_00_000 * 100))
                res = network.send(NET, "exchange_a", "ap_redeem", {"amount": amount})
                network.log(NET, "exchange_a", f"AP redeem {amount} paise", res)
                return self._json(res)
            if self.path == "/api/sim":
                summary = exchange.sim_market(NET, int(req.get("days", 30)))
                network.log(NET, "exchange_a", f"market sim {summary['days']} days",
                            {"ok": True, "result": summary})
                return self._json({"ok": True, **summary})
            if self.path == "/api/train":
                try:
                    res = fraud.train(NET["chain"])
                    network.log(NET, "fraud_ops", "train fraud thresholds",
                                {"ok": True, "result": res})
                    return self._json({"ok": True, **res})
                except ValueError as e:
                    return self._json({"ok": False, "err": str(e)})
            if self.path == "/api/tx":
                name = req.get("wallet")
                if name not in NET["wallets"]:
                    return self._json({"ok": False, "err": f"unknown wallet {name}"}, 400)
                res = network.send(NET, name, req.get("type", ""), req.get("payload", {}))
                network.log(NET, name, req.get("label", req.get("type", "tx")), res)
                return self._json(res)
            return self._json({"err": "not found"}, 404)


def serve(port: int = PORT):
    boot()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"SAATHI chain console on http://127.0.0.1:{port}")
    httpd.serve_forever()


if __name__ == "__main__":
    p = int(sys.argv[2]) if len(sys.argv) > 2 else PORT
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        serve(p)
    else:
        print("usage: python api.py serve [port]")
