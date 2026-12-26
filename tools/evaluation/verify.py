"""Evaluator-only manifest review. No CAD calls or publication of customer assets."""
from pathlib import Path
from collections import Counter
import argparse
import json

from .inventory import verified_copy


def groups(items):
    for item in items:
        yield item
        yield from groups(item["children"])


def review(root: Path):
    records = []
    entries = json.loads((root / "manifest.json").read_text(encoding="utf8"))
    seen = set()
    for item in entries:
        copy = verified_copy(root, item)
        if copy.name in seen:
            raise ValueError("Duplicate case")
        seen.add(copy.name)
        evidence = json.loads(copy.with_suffix(".json").read_text(encoding="utf8"))
        if (evidence.get("status") != "observed" or evidence.get("sha256") != item["sha256"]
                or evidence.get("document") != copy.name
                or not all(evidence.get(k) is True for k in ("read_only", "original_unchanged", "copy_unchanged"))):
            raise ValueError("Observation does not match snapshot")
        tree = list(groups(evidence["groups"]))
        counts = Counter(obj["type"] for group in tree for obj in group["features"])
        records.append({"id": copy.stem, "sets": len(tree), "features": sum(counts.values()),
                        "explicit_surfaces": counts["HybridShapeSurfaceExplicit"],
                        "axis_count": len(evidence["axes"]), "source": "evaluation_only"})
    if not records:
        raise ValueError("Missing intake records")
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    print(json.dumps(review(parser.parse_args().root), indent=2))
