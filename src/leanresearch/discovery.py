"""Semantic Lean Finder search with exact replay and local lexical matching."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from http.client import HTTPException
from math import log
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.request import Request, urlopen

from .config import data_root

API = "https://lean-lsp-proxy.leanfinder.workers.dev"
VERSION = "v4.28.0"
MAX_BYTES = 2_000_000
DEFAULT_LIMIT = 5


def offline() -> bool:
    """Let a restricted task force all Lean Finder lookups to use saved evidence."""
    return os.environ.get("LEANRESEARCH_OFFLINE", "").strip().lower() not in {
        "",
        "0",
        "no",
        "false",
        "off",
    }


class DiscoveryError(Exception):
    """The service or saved response could not be used."""


class CacheMiss(DiscoveryError):
    """Exact query unavailable offline."""


@dataclass(frozen=True)
class Hit:
    rank: int
    formal_name: str
    kind: str
    type: str
    url: str


@dataclass(frozen=True)
class Search:
    query: str
    version: str
    limit: int
    retrieved_at: str
    hits: tuple[Hit, ...]


def _payload(query, version, limit):
    if not isinstance(query, str) or not query.strip() or len(query) > 4000:
        raise ValueError("Provide a nonempty query of at most 4000 characters")
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("limit must be an integer from 1 to 20")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("version is required")
    return {"inputs": query.strip(), "version": version, "top_k": limit}


def _key(request):
    return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()


def _hits(rows, limit):
    if not isinstance(rows, list) or len(rows) > limit:
        raise DiscoveryError("Expected a ranked list of results within the requested limit")
    hits = []
    for rank, row in enumerate(rows, 1):
        keys = ("formal_name", "kind", "type", "url")
        if not isinstance(row, dict) or any(
            not isinstance(row.get(k), str) or not row[k].strip() for k in keys
        ):
            raise DiscoveryError(f"Incomplete result at rank {rank}")
        if not row["url"].startswith("https://"):
            raise DiscoveryError("Expected an HTTPS source URL")
        hits.append(Hit(rank, *(row[k] for k in keys)))
    return tuple(hits)


def _fetch(request, timeout):
    message = Request(
        API,
        data=json.dumps(request).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "leanresearch"},
    )
    try:
        with urlopen(message, timeout=timeout) as response:
            data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise DiscoveryError("Response too large")
        body = json.loads(data)
    except (OSError, URLError, HTTPException, ValueError) as exc:
        raise DiscoveryError(f"Lean Finder request failed: {exc}") from exc
    if not isinstance(body, dict) or "error" in body:
        raise DiscoveryError("Lean Finder returned an error")
    return _hits(body.get("results"), request["top_k"])


def validate_search(data: dict) -> Search:
    """Validate a serialized response before citing a declaration by rank."""
    try:
        request = _payload(data["query"], data["version"], data["limit"])
        if data["query"] != request["inputs"]:
            raise ValueError("Snapshot key mismatch")
        timestamp = data["retrieved_at"]
        if isinstance(timestamp, str) and timestamp.endswith("Z"):
            timestamp = timestamp[:-1] + "+00:00"  # Python 3.10 needs an explicit UTC offset.
        if datetime.fromisoformat(timestamp).tzinfo is None:
            raise ValueError("Missing timezone")
        hits = _hits(data["hits"], data["limit"])
        if any(
            type(row["rank"]) is not int or row["rank"] != h.rank
            for row, h in zip(data["hits"], hits)
        ):
            raise ValueError("Broken rank order")
        return Search(data["query"], data["version"], data["limit"], data["retrieved_at"], hits)
    except (KeyError, TypeError, ValueError) as exc:
        raise DiscoveryError(f"Invalid Lean Finder response: {exc}") from exc


def read_search(path: Path) -> Search:
    """Reject misplaced or malformed snapshots, including noncontiguous ranks."""
    try:
        if path.is_symlink():
            raise ValueError("Unexpected snapshot link")
        result = validate_search(json.loads(path.read_text(encoding="utf-8")))
        request = _payload(result.query, result.version, result.limit)
        if path.name != _key(request) + ".json":
            raise ValueError("Snapshot key mismatch")
        return result
    except (DiscoveryError, ValueError, OSError) as exc:
        raise DiscoveryError(f"Invalid snapshot {path}: {exc}") from exc


def _library(root=None):
    library = data_root(root) / "library"
    if library.is_symlink():
        raise ValueError(f"Unexpected library link: {library}")
    return library


def search(
    query: str,
    *,
    cache: Path | str | None = None,
    limit: int = DEFAULT_LIMIT,
    version: str = VERSION,
    online: bool = True,
    refresh: bool = False,
    timeout: float = 25,
) -> Search:
    """Replay an exact hit or send the public mathematical query to Lean Finder.

    For private or sealed work use online=False or set LEANRESEARCH_OFFLINE=1.
    Only refresh=True replaces an existing snapshot.
    """
    payload = _payload(query, version, limit)
    online = online and not offline()
    if refresh and not online:
        raise ValueError("Cannot refresh a Lean Finder snapshot in offline mode")
    if cache is None:
        cache = _library()
    path = Path(cache) / (_key(payload) + ".json")
    if path.exists() and not refresh:
        return read_search(path)
    if not online:
        raise CacheMiss(
            "Exact query not cached. Offline mode allows saved results only. Try match."
        )
    if not 0 < timeout <= 120:
        raise ValueError("timeout must be in (0, 120]")
    hits = _fetch(payload, timeout)
    result = Search(payload["inputs"], version, limit, datetime.now(timezone.utc).isoformat(), hits)
    _save_search(path, result)
    return result


def _save_search(path, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        tmp.write(json.dumps(asdict(result), ensure_ascii=False, indent=2) + "\n")
    Path(tmp.name).replace(path)


def managed_search(query: str, *, library: Path, archive: Path, online=True) -> Search:
    """Pin the exact response seen by this run, even if the shared library changes."""
    path = archive / (_key(_payload(query, VERSION, DEFAULT_LIMIT)) + ".json")
    if path.exists():
        return read_search(path)
    result = search(query, cache=library, online=online)
    _save_search(path, result)
    return result


def trial_search(query: str, *, root: Path, online: bool = True) -> Search:
    """Log a participant's lookup separately from experiments in its own workspace.

    Use a single writer per trial. Preserve even empty responses and failed attempts.
    Only the public mathematical question goes to the service.
    """
    cache = root / "library"
    started = time.monotonic()
    event = dict(started=time.time(), query=query.strip() if isinstance(query, str) else "")
    try:
        path = cache / (_key(_payload(query, VERSION, DEFAULT_LIMIT)) + ".json")
        origin = "cache" if path.exists() else "online"
        result = search(query, cache=cache, online=online)
        event.update(
            exit=0,
            origin=origin,
            snapshot=path.name,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        return result
    except (DiscoveryError, ValueError, OSError) as exc:
        event.update(exit=1, origin="error", error=str(exc))
        raise
    finally:
        event["seconds"] = time.monotonic() - started
        with (root / "searches.jsonl").open("a", encoding="utf-8") as log:
            print(json.dumps(event), file=log)


def _trial_record(query: str, root: Path, online: bool) -> dict:
    record = asdict(trial_search(query, root=root, online=online))
    record["hits"] = list(record["hits"])
    return record


def trial_search_many(
    queries: list[str] | tuple[str, ...], *, root: Path, online: bool = True
) -> list[dict]:
    """Search distinct public questions in order and preserve per-question failures."""
    if (
        not isinstance(queries, (list, tuple))
        or not queries
        or not all(isinstance(q, str) for q in queries)
    ):
        raise ValueError("Supply a nonempty array of mathematical questions as strings")
    rows = []
    for query in dict.fromkeys(q.strip() for q in queries):
        try:
            result = _trial_record(query, root, online)
        except (DiscoveryError, ValueError, OSError) as exc:
            rows.append(dict(query=query, result=None, error=str(exc)))
        else:
            rows.append(dict(query=query, result=result, error=None))
    return rows


def trial_search_input(text: str, *, root: Path, online: bool = True) -> dict | list[dict]:
    """Read one plain question or a JSON array from a staged search command."""
    if text.lstrip().startswith("["):
        try:
            queries = json.loads(text)
        except json.JSONDecodeError:
            # Keep interval or Lean typeclass prefixes in plain questions.
            # A broken batch must not be sent verbatim as one public query.
            if re.match(r'\s*\[\s*["{]', text):
                raise
        else:
            return trial_search_many(queries, root=root, online=online)
    return _trial_record(text, root, online)


@dataclass(frozen=True)
class Match:
    hit: Hit
    source_query: str
    version: str
    score: float


def _tokens(text):
    return set(re.findall(r"[^\W_]+", text.casefold())) - set(
        "i a an the if of for on is how to in any with and can by or at".split()
    )


def match(
    query: str,
    *,
    cache: Path | str | None = None,
    limit: int = DEFAULT_LIMIT,
    version: str = VERSION,
) -> list[Match]:
    """Lexical ranking of saved hits. The result retains its original semantic rank."""
    request = _payload(query, version, limit)
    terms = _tokens(request["inputs"])
    if cache is None:
        cache = _library()
    paths = sorted(Path(cache).glob("*.json"))
    if not paths:
        raise CacheMiss("No Lean Finder snapshots in this directory")
    records = map(read_search, paths)
    return _rank((r for r in records if r.version == version), terms, limit)


def _rank(records, terms, limit):
    docs = []
    df = Counter()
    for record in records:
        for hit in record.hits:
            fields = [_tokens(hit.formal_name), _tokens(record.query), _tokens(hit.type)]
            df.update(set.union(*fields))
            docs.append((record, hit, fields))
    found = {}
    for record, hit, fields in docs:
        score = sum(
            weight * log(1 + len(docs) / df[term])
            for field, weight in zip(fields, (3, 2, 1))
            for term in sorted(field & terms)
        )
        if score:
            score = round(score / (1 + (hit.rank - 1) / 10), 8)
            prev = found.get(hit.formal_name)
            if prev is None or prev.score < score:
                found[hit.formal_name] = Match(hit, record.query, record.version, score)
    return sorted(found.values(), key=lambda m: (-m.score, m.hit.formal_name))[:limit]
