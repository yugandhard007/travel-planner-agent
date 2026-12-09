"""Command line entry points.

    travel-planner chat               interactive chat with the agent
    travel-planner ask "question"     one question, prints tool trace + answer
    travel-planner build              (re)build the SQLite DB and Chroma index
"""

from __future__ import annotations

import argparse
import json

from .db import build_db


def _print_turn(res) -> None:
    for s in res.steps:
        print(f"  -> {s.tool}({json.dumps(s.args, ensure_ascii=False)})  [{s.ms} ms]")
    print("\n" + res.answer + "\n")


def main() -> None:
    p = argparse.ArgumentParser(prog="travel-planner")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    a = sub.add_parser("ask")
    a.add_argument("question")
    a.add_argument("--user", default="default")
    c = sub.add_parser("chat")
    c.add_argument("--user", default="default")
    args = p.parse_args()

    if args.cmd == "build":
        from .rag import GuideIndex

        print("db:", build_db())
        print("chunks:", GuideIndex().build())
        return

    from .agent import TravelAgent

    agent = TravelAgent(user_id=args.user)
    if args.cmd == "ask":
        _print_turn(agent.chat(args.question))
        return
    print("Travel planner. Type 'quit' to exit, 'memory' to see what I remember.")
    while True:
        try:
            q = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if q in {"quit", "exit"}:
            break
        if q == "memory":
            print(agent.toolbox.memory.recall() or "(nothing yet)")
            continue
        if q:
            _print_turn(agent.chat(q))


if __name__ == "__main__":
    main()
