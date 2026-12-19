"""Explicit Lean Finder network access and reproducible local retrieval."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from math import log
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.request import Request, urlopen

API = "https://lean-lsp-proxy.leanfinder.workers.dev"
VERSION = "v4.28.0"
MAX_BYTES = 2_000_000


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
        headers={"Content-Type": "application/json", "User-Agent": "leanresearch/0.1"},
    )
    try:
        with urlopen(message, timeout=timeout) as response:
            data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise DiscoveryError("Response too large")
        body = json.loads(data)
    except (OSError, URLError, ValueError) as exc:
        raise DiscoveryError(f"Lean Finder request failed: {exc}") from exc
    if not isinstance(body, dict) or "error" in body:
        raise DiscoveryError("Lean Finder returned an error")
    return _hits(body.get("results"), request["top_k"])


def read_search(path: Path) -> Search:
    """Load one snapshot, rejecting broken metadata and noncontiguous ranks."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        request = _payload(data["query"], data["version"], data["limit"])
        if path.name != _key(request) + ".json" or data["query"] != request["inputs"]:
            raise ValueError("Snapshot key mismatch")
        if datetime.fromisoformat(data["retrieved_at"]).tzinfo is None:
            raise ValueError("Missing timezone")
        hits = _hits(data["hits"], data["limit"])
        if any(row["rank"] != h.rank for row, h in zip(data["hits"], hits)):
            raise ValueError("Broken rank order")
        return Search(data["query"], data["version"], data["limit"], data["retrieved_at"], hits)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise DiscoveryError(f"Invalid snapshot {path}: {exc}") from exc


def search(
    query: str,
    *,
    cache: Path | str,
    limit: int = 5,
    version: str = VERSION,
    online: bool = False,
    refresh: bool = False,
    timeout: float = 25,
) -> Search:
    """Replay the exact request. Network calls require explicit opt-in."""
    payload = _payload(query, version, limit)
    if refresh and not online:
        raise ValueError("refresh requires online=True")
    path = Path(cache) / (_key(payload) + ".json")
    if path.exists() and not refresh:
        return read_search(path)
    if not online:
        raise CacheMiss("Exact query not cached. Try local match or opt into online search.")
    if not 0 < timeout <= 120:
        raise ValueError("timeout must be in (0, 120]")
    hits = _fetch(payload, timeout)
    result = Search(payload["inputs"], version, limit, datetime.now(timezone.utc).isoformat(), hits)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        tmp.write(json.dumps(asdict(result), ensure_ascii=False, indent=2) + "\n")
    Path(tmp.name).replace(path)
    return result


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


def match(query: str, *, cache: Path | str, limit: int = 5, version: str = VERSION) -> list[Match]:
    """Lexical ranking of saved hits. The result retains its original semantic rank."""
    request = _payload(query, version, limit)
    terms = _tokens(request["inputs"])
    paths = sorted(Path(cache).glob("*.json"))
    if not paths:
        raise CacheMiss("No Lean Finder snapshots in this directory")
    docs = []
    df = Counter()
    for path in paths:
        record = read_search(path)
        if record.version != version:
            continue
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
