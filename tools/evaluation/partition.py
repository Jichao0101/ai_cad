"""Evaluation-side partition and release checks. Never copy raw CAD into model context."""
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .inventory import digest


@dataclass(frozen=True)
class Case:
    case_id: str
    project: str
    family: str
    original_hash: str
    partition: Literal["development", "holdout"]
    source: Literal["paired", "history", "synthetic", "finished_only"]


@dataclass(frozen=True)
class Release:
    case_id: str
    relative_file: str
    input_hash: str
    review_ref: str
    references_verified: bool
    answer_removed: bool


def _hash(value: str) -> bool:
    return len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def partition(cases: list[Case]) -> dict[str, Case]:
    """Require explicit provenance. Repeated source, project or family cannot span groups."""
    result = {}
    assigned = {}
    for case in cases:
        if not all(s.strip() and s.strip().casefold() not in ("unknown", "unverified", "未知")
                   for s in (case.project, case.family, case.case_id)):
            raise ValueError("Missing project, family or case identity")
        if not _hash(case.original_hash) or case.partition not in ("development", "holdout"):
            raise ValueError("Invalid source or partition")
        if case.source not in ("paired", "history", "synthetic", "finished_only"):
            raise ValueError("Unverified source type")
        if case.case_id.casefold().strip() in {key.casefold().strip() for key in result}:
            raise ValueError("Repeated case identity")
        for category, value in (("project", case.project), ("family", case.family),
                                ("original_hash", case.original_hash)):
            key = (category, value.strip().casefold())
            if assigned.setdefault(key, case.partition) != case.partition:
                raise ValueError(f"Partition overlap: {category}")
        result[case.case_id] = case
    return result


def approved_inputs(cases: list[Case], releases: list[Release], staging: Path,
                    evaluation: Path, group: str) -> list[Path]:
    """Only an independently reviewed input is eligible. Full evidence stays evaluator-side."""
    approved = partition(cases)
    staging = staging.resolve(strict=True)
    evaluation = evaluation.resolve(strict=True)
    if staging.is_relative_to(evaluation) or evaluation.is_relative_to(staging):
        raise ValueError("Evaluation and staging must be separate")
    if group not in ("development", "holdout"):
        raise ValueError("Invalid partition")
    blocked = {c.original_hash for c in cases}
    blocked.update(digest(p) for p in evaluation.rglob("*") if p.is_file() and p.suffix.lower() == ".catpart")
    used = set()
    seen_cases = set()
    output = []
    for release in releases:
        case = approved.get(release.case_id)
        if not case or case.source == "finished_only" or release.case_id in seen_cases:
            raise ValueError("Only one independently prepared input per case")
        if not (release.review_ref.strip() and release.references_verified is True
                and release.answer_removed is True):
            raise ValueError("Review of model contents and dependencies required")
        raw = Path(release.relative_file)
        path = (staging / raw).resolve(strict=True)
        if (raw.anchor or ".." in raw.parts or path != staging / raw or not path.is_relative_to(staging)
                or path.suffix.lower() != ".catpart" or not path.is_file()):
            raise ValueError("Invalid candidate path")
        actual = digest(path)
        if actual != release.input_hash or actual in blocked or actual in used:
            raise ValueError("Unreviewed or duplicated CAD content")
        seen_cases.add(case.case_id)
        used.add(actual)
        if case.partition == group:
            output.append(path)
    return output
