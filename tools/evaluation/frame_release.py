"""Prepare the known synthetic P4 pair for controlled development. No customer inputs."""
from argparse import ArgumentParser
from pathlib import Path
import shutil
import stat

from .frozen import exclusive
from .inventory import digest


FRAME = "8583f93281bdf67ea1e35eeb42fe3226dc17106ea67a8a62993473784a28d170"
REFERENCE = "b094b3a830ba912327fd3eb86789502a09f1b5549bfc71270475d48ebe266107"


def control_release(frame_hash, reference_hash):
    return {
        "cases": [{"case_id": "frame", "project": "controlled-frame", "family": "generated-frame",
                   "original_hash": reference_hash, "partition": "development", "source": "synthetic"}],
        "releases": [{"case_id": "frame", "relative_file": "input.CATPart", "input_hash": frame_hash,
                      "review_ref": "synthetic SheetGeometry, P4.3 generated before fill",
                      "references_verified": True, "answer_removed": True}],
        "roles": {"frame": [{"role": name.lower(), "feature": name, "groups": ["SheetGeometry"]}
                            for name in ("West", "East", "South", "North", "Guide")]},
        "model": {"mode": "control"},
        "knowledge": {"review_ref": "controlled observation only",
                      "scope": {"project": "surface-evaluation", "stage": "inspection", "revision": "1"},
                      "rules": [{"key": "inspect", "kind": "clarification", "version": "1", "topic": "boundary",
                                 "source": "controlled inspection",
                                 "quote": "只读观察自由边。开口用途和授权范围明确后才可决定是否补面。",
                                 "conclusion": "inspect_before_repair"}]},
    }


def prepare(folder, frame, reference):
    if digest(frame) != FRAME or digest(reference) != REFERENCE:
        raise ValueError("This fixture accepts only the recorded generated pair")
    folder.mkdir(parents=True, exist_ok=False)
    for source, target in ((frame, folder / "inputs/input.CATPart"),
                           (reference, folder / "answers/reference.CATPart")):
        target.parent.mkdir()
        shutil.copyfile(source, target)
        target.chmod(stat.S_IREAD)
        if digest(target) != digest(source):
            raise ValueError("Snapshot changed during preparation")
    exclusive(folder / "release.json", control_release(FRAME, REFERENCE))


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("frame", type=Path)
    p.add_argument("reference", type=Path)
    args = p.parse_args()
    prepare(args.folder, args.frame, args.reference)
