"""Small CLI for evidence retrieval, exact replay and local search."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .discovery import DEFAULT_CACHE, DEFAULT_LIMIT, VERSION, DiscoveryError, match, search
from .journal import Journal


def main():
    parser = argparse.ArgumentParser(prog="leanresearch")
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("search", "match"):
        cmd = commands.add_parser(
            name,
            help="semantic Lean Finder search (online on a miss)"
            if name == "search"
            else "local lexical search",
            description=(
                "Send public mathematical queries to Lean Finder on cache misses. "
                "Keep private inputs out. LEANRESEARCH_OFFLINE=1 forces local replay."
                if name == "search"
                else "Rank saved declarations locally by word overlap."
            ),
        )
        cmd.add_argument("query")
        cmd.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
        cmd.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
        cmd.add_argument("--version", default=VERSION)
        if name == "search":
            mode = cmd.add_mutually_exclusive_group()
            mode.add_argument(
                "--offline",
                dest="online",
                action="store_false",
                help="only replay an exact saved response",
            )
            mode.add_argument(
                "--online",
                dest="online",
                action="store_true",
                help="query Lean Finder on a miss (default)",
            )
            cmd.set_defaults(online=True)
            cmd.add_argument("--refresh", action="store_true", help="replace a cached response")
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
