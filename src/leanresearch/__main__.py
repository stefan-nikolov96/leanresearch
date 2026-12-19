"""Small CLI for evidence retrieval, exact replay and local search."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .discovery import VERSION, DiscoveryError, match, search
from .journal import Journal


def main():
    parser = argparse.ArgumentParser(prog="leanresearch")
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("search", "match"):
        cmd = commands.add_parser(
            name, help="exact Lean Finder lookup" if name == "search" else "local lexical search"
        )
        cmd.add_argument("query")
        cmd.add_argument("--cache", type=Path, default=Path(".leanresearch/library"))
        cmd.add_argument("--limit", type=int, default=5)
        cmd.add_argument("--version", default=VERSION)
        if name == "search":
            cmd.add_argument(
                "--online",
                action="store_true",
                help="send the query to Lean Finder on a cache miss",
            )
            cmd.add_argument("--refresh", action="store_true")
    show = commands.add_parser("evidence", help="export the ordered events for one run")
    show.add_argument("database", type=Path)
    show.add_argument("run")
    args = vars(parser.parse_args())
    action = args.pop("action")
    try:
        if action == "search":
            result = asdict(search(**args))
        elif action == "match":
            result = [asdict(m) for m in match(**args)]
        else:
            if not args["database"].is_file():
                parser.error("Evidence database does not exist")
            result = Journal(args["database"]).entries(args["run"])
    except (DiscoveryError, ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
