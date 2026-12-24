"""CLI for research projects, evidence retrieval, exact replay and local search."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import sys

from .config import configure, data_root
from .discovery import DEFAULT_LIMIT, VERSION, DiscoveryError, _library, match, search
from .journal import Journal


def _project_commands(commands):
    parser = commands.add_parser("project", help="organize local research projects")
    parser.add_argument(
        "--root", dest="catalog_root", type=Path, help="override just the project catalog"
    )
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("list", help="summarize the local catalog")
    init = actions.add_parser("init", help="create a project")
    init.add_argument("project")
    init.add_argument("--title", required=True)
    for name, description in (
        ("snapshot", "copy inputs into the managed data root"),
        ("dataset", "link an existing file in place"),
    ):
        dataset = actions.add_parser(name, help=description)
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


def _project(root, command, project=None, catalog_root=None, **args):
    from .projects import Project, catalog

    root = catalog_root if catalog_root is not None else data_root(root) / "projects"
    if command in ("list", "check"):
        return catalog(root, project, check=command == "check")
    target = Project(root, project)
    if command == "show":
        return target.describe(args["investigation"])
    if command == "problem":
        path = target.problem(args.pop("id"), **args)
    elif command == "init":
        path = target.create(args["title"])
    elif command == "snapshot":
        path = target.snapshot(
            args["id"], args["file"], args["source"], store=root.parent / "datasets"
        )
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


def _workspace_commands(commands):
    commands.add_parser("home", help="show the effective research data root")
    config = commands.add_parser("configure", help="save a research data root for this user")
    config.add_argument("directory", type=Path)
    summary = commands.add_parser("summary", help="summarize recorded outcomes and feedback")
    summary.add_argument("project", nargs="?")
    for action, description in (
        ("dossier", "read agent-directed research evidence"),
        ("compare", "compare saved agent-directed experiments in order"),
        ("start", "start a managed reviewed discovery study"),
        ("pending", "read the current decision request"),
        ("submit", "answer a request with one JSON object on stdin"),
        ("resume", "recover a paused study"),
        ("feedback", "append optional user feedback outside the study"),
    ):
        cmd = commands.add_parser(action, help=description)
        cmd.add_argument("project")
        cmd.add_argument("investigation")
        if action == "feedback":
            cmd.add_argument("--useful", choices=("yes", "no"))
            cmd.add_argument("--implemented", choices=("yes", "no"))
            cmd.add_argument("--note")
            continue
        cmd.add_argument("--run", dest="run_id", default="main")
        if action == "dossier":
            cmd.add_argument("--target")
        if action == "compare":
            cmd.add_argument("ids", nargs="+", help="experiment IDs, baseline first")
            cmd.add_argument(
                "--analyze", action="store_true", help="explain differences and warnings"
            )
            for flag in ("minimize", "maximize"):
                cmd.add_argument(
                    "--" + flag,
                    action="append",
                    default=[],
                    metavar="METRIC",
                    help="declare a metric direction for --analyze (repeatable)",
                )
        if action == "start":
            cmd.add_argument("--prompt", required=True)
            cmd.add_argument("--dataset", dest="datasets", action="append", default=[])
            cmd.add_argument("--offline", dest="search_online", action="store_false")
        if action == "submit":
            cmd.add_argument("request")
            cmd.add_argument("--execution-ms", type=int)


def _workspace(root, action, **args):
    if action == "configure":
        return {"configured_root": str(configure(args["directory"]))}
    home = data_root(root)
    if action == "home":
        return {"root": str(home), "python": sys.executable}
    if action == "summary":
        from .outcomes import summary

        return summary(home, **args)
    if action == "feedback":
        from .outcomes import feedback

        for key in ("useful", "implemented"):
            if args[key] is not None:
                args[key] = args[key] == "yes"
        return feedback(home, **args)

    if action in ("dossier", "compare"):
        from . import research

        study = research.open(
            args["project"], args["investigation"], root=home, run_id=args["run_id"]
        )
        if action == "dossier":
            return study.dossier(args["target"])
        if set(args["minimize"]) & set(args["maximize"]):
            raise ValueError("A metric cannot be both minimized and maximized")
        directions = dict.fromkeys(args["minimize"], "min") | dict.fromkeys(args["maximize"], "max")
        return study.compare(args["ids"], analyze=args["analyze"], directions=directions or None)

    from .workspace import Workspace

    request = args.pop("request", None)
    execution_ms = args.pop("execution_ms", None)
    run = Workspace(home).open(**args)
    if action == "submit":
        reply = json.load(sys.stdin)
        if not isinstance(reply, dict):
            raise ValueError("Expected a JSON object")
        result = run.submit(request, reply, execution_ms=execution_ms)
    elif action == "pending":
        result = {"pending": run.pending()}
    elif action == "start":
        result = run.start()
    else:
        result = run.resume()
    return dict(
        path=str(run.path),
        results=str(run.results),
        pending=result.get("pending"),
        status=result.get("status"),
        shortlist=result.get("shortlist", []),
        reason=result.get("reason"),
    )


def _capabilities(commands):
    find = commands.add_parser(
        "find",
        help="search several public mathematical questions and group Lean Finder hits",
        description="Cache misses send queries to public Lean Finder. Use only public mathematics.",
    )
    find.add_argument("queries", nargs="+")
    find.add_argument("--offline", dest="online", action="store_false")
    history = commands.add_parser(
        "history", help="browse or expand saved Lean Finder results locally"
    )
    history.add_argument("query", nargs="?", help="local terms or exact declaration name")
    views = history.add_mutually_exclusive_group()
    views.add_argument(
        "--expand", action="store_true", help="show full types and sources for a name"
    )
    views.add_argument("--related", action="store_true", help="show type mentions and co-hits")
    recall = commands.add_parser(
        "recall", help="rank local lessons, findings and recorded evidence"
    )
    recall.add_argument("project")
    recall.add_argument("query")
    recall.add_argument("--source", help="lesson, finding, experiment, hypothesis or verification")
    recall.add_argument("--include-project", dest="include_projects", action="append", default=[])
    for cmd in (find, history, recall):
        cmd.add_argument("--limit", type=int, default=DEFAULT_LIMIT)


def main():
    parser = argparse.ArgumentParser(prog="leanresearch")
    parser.add_argument("--root", type=Path, help="override the research data root")
    commands = parser.add_subparsers(dest="action", required=True)
    _project_commands(commands)
    _workspace_commands(commands)
    _capabilities(commands)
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
        cmd.add_argument("--cache", type=Path)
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
        ("handoff", "export independently reviewed research directions for development"),
        ("solution", "export the confirmed solution from a reviewed run"),
    ):
        show = commands.add_parser(name, help=description)
        show.add_argument("database", type=Path)
        show.add_argument("run")
    args = vars(parser.parse_args())
    action = args.pop("action")
    root = args.pop("root")
    try:
        if action in ("search", "match") and args["cache"] is None:
            args["cache"] = _library(root)
        if action == "find":
            from .finder import find

            result = find(*args.pop("queries"), root=root, **args).compact()
        elif action == "history":
            from .finder import history

            expand, related = args.pop("expand"), args.pop("related")
            if (expand or related) and not args["query"]:
                parser.error("Provide a declaration name")
            matches = history(root=root, **args)
            if expand:
                result = matches.expand(args["query"])
            elif related:
                result = matches.related(args["query"])
            else:
                result = matches.compact()
        elif action == "recall":
            from .memory import recall

            result = recall(root=root, **args)
        elif action == "search":
            result = asdict(search(**args))
        elif action == "match":
            result = [asdict(m) for m in match(**args)]
        elif action == "project":
            result = _project(root, **args)
        elif action == "handoff":
            from .checkpoints import handoff

            result = handoff(args["database"], args["run"])
            if result is None:
                parser.error("No reviewed research handoff for this run")
        elif action == "solution":
            from .checkpoints import solution

            result = solution(args["database"], args["run"])
            if result is None:
                parser.error("No confirmed solution for this run")
        elif action == "evidence":
            if not args["database"].is_file():
                parser.error("Evidence database does not exist")
            result = Journal(args["database"]).entries(args["run"])
        else:
            result = _workspace(root, action, **args)
    except (DiscoveryError, ImportError, ValueError, OSError, sqlite3.Error, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if action == "find" and result["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
