"""Verify an unsimplified join by matching each original face and both owners of each seam."""
from .construction import same_surface
from .seam import sampled_seam


def verify_stitch(rule, targets, patch, supports, joined):
    if set(supports) != {edge["role"] for edge in targets}:
        raise ValueError("Support selection differs from the verified seam")
    faces = joined["faces"]
    expected = {**supports, None: patch}
    if len(faces) != len(expected):
        return {"passed": False, "reason": "unexpected_face_count"}
    ids = {}
    for role, surface in expected.items():
        matches = [face["id"] for face in faces if same_surface(face, surface)]
        if len(matches) != 1 or matches[0] in ids.values():
            return {"passed": False, "reason": "ambiguous_face_mapping"}
        ids[role] = matches[0]
    edges = [e for e in joined["edges"] if ids[None] in e["faces"] and e["kind"] == "shared"]
    result = sampled_seam(rule, targets, edges)
    if not result["passed"]:
        return result
    owners = {edge["id"]: set(edge["faces"]) for edge in edges}
    for pair in result["samples"]:
        if owners[pair["candidate_edge"]] != {ids[None], ids[pair["support"]]}:
            return dict(result, passed=False, reason="wrong_seam_owner")
    return dict(result, shared_seams=len(edges), patch_face=ids[None])
