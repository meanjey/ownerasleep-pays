"""Command line: seed / run / merchant / kill / replay / status.

`python -m pays run` is the demo: it starts the x402 merchant in-process
(mock settlement), works the seeded mailbox end to end, and prints a digest.
With `--live` the merchant settles on Celo mainnet and the agent signs with
the real wallet through the Node bridge (see chain/).
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import time
from http.server import HTTPServer

from . import seed as seed_mod
from .agent import Agent
from .merchant import Merchant, make_handler
from .signer import LocalDemoSigner, NodeBridgeSigner
from .store import Store
from .trace import Trace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _root(args) -> str:
    return os.path.abspath(args.root) if args.root else ROOT


def _start_merchant(root: str, port: int, mode: str) -> Merchant:
    data_dir = os.path.join(root, "data")
    if mode == "live":
        key_path = os.path.expanduser("~/.ownerasleep-pays/merchant-key.json")
        with open(key_path, "r", encoding="utf-8") as fh:
            pay_to = json.load(fh)["address"]
        chain_dir = os.path.join(root, "chain")
    else:
        with open(os.path.join(data_dir, "demo-merchant.json"), "r", encoding="utf-8") as fh:
            from .signer import privkey_to_address
            pay_to = privkey_to_address(bytes.fromhex(json.load(fh)["private_key"][2:]))
        chain_dir = ""
    merchant = Merchant(pay_to, mode=mode, chain_dir=chain_dir)
    server = HTTPServer(("127.0.0.1", port), make_handler(merchant))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return merchant


def cmd_seed(args) -> int:
    root = _root(args)
    info = seed_mod.seed(root, merchant_port=args.port)
    print(json.dumps(info, indent=2))
    return 0


def cmd_run(args) -> int:
    root = _root(args)
    data_dir = os.path.join(root, "data")
    store = Store(data_dir)
    mode = "live" if args.live else "mock"
    _start_merchant(root, args.port, mode)
    time.sleep(0.2)
    if args.live:
        signer = NodeBridgeSigner(os.path.join(root, "chain"))
    else:
        with open(os.path.join(data_dir, "demo-signer.json"), "r", encoding="utf-8") as fh:
            signer = LocalDemoSigner(json.load(fh)["private_key"])
    run_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    trace = Trace(os.path.join(root, "traces"), run_id)

    def _sigint(_sig, _frame):
        trace.emit("run_killed", detail="SIGINT")
        trace.close()
        raise SystemExit(130)

    signal.signal(signal.SIGINT, _sigint)
    agent = Agent(root=root, store=store, trace=trace, signer=signer)
    summary = agent.run()
    md_path = trace.close()
    print(json.dumps(summary, indent=2))
    print(f"trace: {md_path}")
    for entry in store.read("outbox", []):
        print(f"\n--- outbox → {entry['to']} · {entry['subject']}\n{entry['body']}")
    return 130 if summary.get("killed") else 0


def cmd_merchant(args) -> int:
    from .merchant import serve
    serve(args.port, args.pay_to, args.mode,
          os.path.join(_root(args), "chain") if args.mode == "live" else "")
    return 0


def cmd_kill(args) -> int:
    root = _root(args)
    with open(os.path.join(root, "KILL"), "w", encoding="utf-8") as fh:
        fh.write("killed by owner\n")
    print("KILL file created; the agent stops at its next step.")
    return 0


def cmd_replay(args) -> int:
    with open(args.trace, "r", encoding="utf-8") as fh:
        for line in fh:
            event = json.loads(line)
            detail = " · ".join(f"{k}={v}" for k, v in event.items()
                                 if k not in ("ts", "run", "kind"))
            print(f"{event['ts']}  {event['kind']:<16} {detail}")
    return 0


def cmd_status(args) -> int:
    root = _root(args)
    store = Store(os.path.join(root, "data"))
    grant = store.read("grant", {})
    ledger = store.read("ledger", {})
    print(json.dumps({"grant": grant, "spent_total": ledger.get("spent_total", {}),
                      "payments": ledger.get("payments", []),
                      "outbox_count": len(store.read("outbox", []))}, indent=2))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="pays")
    parser.add_argument("--root", default="")
    sub = parser.add_subparsers(dest="command", required=True)
    p_seed = sub.add_parser("seed")
    p_seed.add_argument("--port", type=int, default=8402)
    p_seed.set_defaults(fn=cmd_seed)
    p_run = sub.add_parser("run")
    p_run.add_argument("--port", type=int, default=8402)
    p_run.add_argument("--live", action="store_true",
                       help="real wallet signer + on-chain settlement")
    p_run.set_defaults(fn=cmd_run)
    p_merch = sub.add_parser("merchant")
    p_merch.add_argument("--port", type=int, default=8402)
    p_merch.add_argument("--pay-to", required=True)
    p_merch.add_argument("--mode", choices=["mock", "live"], default="mock")
    p_merch.set_defaults(fn=cmd_merchant)
    sub.add_parser("kill").set_defaults(fn=cmd_kill)
    p_replay = sub.add_parser("replay")
    p_replay.add_argument("trace")
    p_replay.set_defaults(fn=cmd_replay)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
