"""Print the blind review queue or grade a complete response file."""

import argparse
import json
from pathlib import Path

from . import grade, queue


def unique_keys(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("queue")
    commands.add_parser("grade").add_argument("answers", type=Path)
    args = parser.parse_args()
    if args.command == "queue":
        result = queue()
    else:
        try:
            raw = args.answers.read_text(encoding="utf-8")
            result = grade(json.loads(raw, object_pairs_hook=unique_keys))
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
