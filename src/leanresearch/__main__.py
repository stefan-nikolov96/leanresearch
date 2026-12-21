"""CLI for research projects, evidence retrieval, exact replay and local search."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3

from .discovery import DEFAULT_CACHE, DEFAULT_LIMIT, VERSION, DiscoveryError, match, search
from .journal import Journal


def _project_commands(commands):
    parser = commands.add_parser("project", help="organize local research projects")
    parser.add_argument("--root", type=Path, default=Path(".leanresearch/projects"))
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("list", help="summarize the local catalog")
    init = actions.add_parser("init", help="create a project")
    init.add_argument("project")
    init.add_argument("--title", required=True)
    dataset = actions.add_parser("dataset", help="register a dataset or its manifest")
    dataset.add_argument("project")
    dataset.add_argument("id")
    dataset.add_argument("file", type=Path)
    dataset.add_argument("--source", required=True)
    problem = actions.add_parser("problem", help="define a problem and its acceptance rule")
    problem.add_argument("project")
    problem.add_argument("id")
    for field in ("objective", "constraints", "acceptance"):
        problem.add_argument("--" + field, required=True)
    problem.add_argument(
        "--evidence", choices=("empirical", "proof", "computation"), default=argparse.SUPPRESS
    )
    for field in ("metric", "baseline"):
        problem.add_argument("--" + field, default=argparse.SUPPRESS)
    study = actions.add_parser("investigate", help="start or link an investigation")
    study.add_argument("project")
    study.add_argument("id")
    study.add_argument("--question", required=True)
    study.add_argument("--problem", dest="problem_id", help="problem ID in this project")
    study.add_argument("--dataset", action="append", default=[], help="dataset ID, repeatable")
    study.add_argument("--link", type=Path, help="existing work directory to register in place")
    show = actions.add_parser("show", help="inspect a project or one investigation")
    show.add_argument("project")
    show.add_argument("investigation", nargs="?")
    check = actions.add_parser("check", help="verify references and fingerprints")
    check.add_argument("project", nargs="?")


def _project(root, command, project=None, **args):
    from .projects import Project, catalog

    if command in ("list", "check"):
        return catalog(root, project, check=command == "check")
    target = Project(root, project)
    if command == "show":
        return target.describe(args["investigation"])
    if command == "problem":
        path = target.problem(args.pop("id"), **args)
    elif command == "init":
        path = target.create(args["title"])
    elif command == "dataset":
        path = target.dataset(args["id"], args["file"], args["source"])
    else:
        path = target.investigate(
            args["id"],
            args["question"],
            datasets=args["dataset"],
            work=args["link"],
            problem=args["problem_id"],
        )
    return {"path": str(path)}


def main():
    parser = argparse.ArgumentParser(prog="leanresearch")
    commands = parser.add_subparsers(dest="action", required=True)
    _project_commands(commands)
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
    for name, description in (
        ("evidence", "export the ordered events for one run"),
        ("solution", "export the confirmed solution from a reviewed run"),
    ):
        show = commands.add_parser(name, help=description)
        show.add_argument("database", type=Path)
        show.add_argument("run")
    args = vars(parser.parse_args())
    action = args.pop("action")
    try:
        if action == "search":
            result = asdict(search(**args))
        elif action == "match":
            result = [asdict(m) for m in match(**args)]
        elif action == "project":
            result = _project(**args)
        elif action == "solution":
            from .checkpoints import solution

            result = solution(args["database"], args["run"])
            if result is None:
                parser.error("No confirmed solution for this run")
        else:
            if not args["database"].is_file():
                parser.error("Evidence database does not exist")
            result = Journal(args["database"]).entries(args["run"])
    except (DiscoveryError, ImportError, ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
