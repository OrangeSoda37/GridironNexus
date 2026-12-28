"""Build read-only BDFD team-search shards from the canonical catalog."""
import hashlib
import json
import string
from collections import defaultdict
from pathlib import Path

INDEX = Path("catalogs/team_index.json")
OUT = Path("catalogs/team_search_v1")
ALPHABET = frozenset(string.ascii_lowercase + string.digits)
# Deliberately below BDFD's 10 MB response ceiling.
MAX_BYTES = 7_500_000


def bucket(value):
    prefix = value.lower()[:2]
    return prefix if len(prefix) == 2 and all(c in ALPHABET for c in prefix) else "other"


def compact(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def build():
    source_bytes = INDEX.read_bytes()
    source = json.loads(source_bytes)
    if source.get("schema") != 1:
        raise ValueError("Unexpected team index schema")
    teams, lookup = source["teams"], source["lookup"]
    if not teams or not lookup:
        raise ValueError("Refusing to publish empty team index")

    shards = defaultdict(lambda: {"schema": 1, "lookup": {}, "teams": {}})
    # Direct team keys are accessible even if they are not used by an alias.
    for key, team in teams.items():
        shards[bucket(key)]["teams"][key] = team

    # Keep alias entries byte-for-byte equivalent as JSON values, including
    # choice ordering, all_keys, match_count, and references to other prefixes.
    for alias, entry in lookup.items():
        shard = shards[bucket(alias)]
        shard["lookup"][alias] = entry
        for team_key in entry.get("keys", []) + entry.get("all_keys", []):
            if team_key not in teams:
                raise ValueError(f"Broken team reference: {alias!r} -> {team_key!r}")
            shard["teams"][team_key] = teams[team_key]
    shards["other"]

    encoded = {}
    for name, shard in sorted(shards.items()):
        payload = compact(shard)
        if len(payload) > MAX_BYTES:
            raise ValueError(f"Shard {name} is {len(payload):,} bytes; split further before publishing")
        encoded[name] = payload

    # Full round-trip validation of every alias and every team key.
    restored = {name: json.loads(payload) for name, payload in encoded.items()}
    for alias, entry in lookup.items():
        shard = restored[bucket(alias)]
        assert shard["lookup"][alias] == entry, alias
        for key in entry.get("keys", []) + entry.get("all_keys", []):
            assert shard["teams"][key] == teams[key], key
    for key, team in teams.items():
        assert restored[bucket(key)]["teams"][key] == team, key
    assert sum(len(s["lookup"]) for s in restored.values()) == len(lookup)
    assert INDEX.read_bytes() == source_bytes, "Canonical index changed during build"

    manifest = {
        "schema": 1,
        "routing": "first-two-lowercase-ascii-alphanumeric-otherwise-other",
        "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
        "team_count": len(teams),
        "alias_count": len(lookup),
        "shard_count": len(encoded),
        "maximum_shard_bytes": max(map(len, encoded.values())),
        "shards": {name: len(payload) for name, payload in encoded.items()},
    }

    # Only touch files in the dedicated derived directory; no catalogs, logos,
    # records, ratings, archive files, or canonical team index are modified.
    OUT.mkdir(parents=True, exist_ok=True)
    desired = {f"{name}.json": payload for name, payload in encoded.items()}
    desired["manifest.json"] = compact(manifest)
    for name, payload in desired.items():
        path = OUT / name
        if not path.exists() or path.read_bytes() != payload:
            path.write_bytes(payload)
    for path in OUT.glob("*.json"):
        if path.name not in desired:
            path.unlink()

    largest = max(encoded, key=lambda name: len(encoded[name]))
    print(f"Validated {len(teams):,} teams and {len(lookup):,} aliases")
    print(f"Published {len(encoded)} shards; largest: {largest}.json ({len(encoded[largest]):,} bytes)")
    print("Canonical team index preserved unchanged.")


if __name__ == "__main__":
    build()
