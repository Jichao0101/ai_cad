"""Generate an evaluation-only, analytically checkable folded sheet, separate from product tools."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import stat
from uuid import uuid4

from ai_cad.backends.catia.session import connect


def create_sheet(pid: int, exe: Path, root: Path, *, variant=False, frame=False, zones=False, filled=False,
                 opening_width=40., frame_depth=20., rail_gap=0.):
    if (frame_depth, rail_gap) != (20., 0.) and (not frame or (frame_depth, rail_gap) not in ((23., 0.), (20., 3.))):
        raise ValueError("Unknown frame variant")
    if opening_width != 40. and (not zones or opening_width != 32.):
        raise ValueError("Unexpected synthetic variant")
    if filled and not zones:
        raise ValueError("Expected multizone fixture")
    if sum((frame, variant, zones)) > 1:
        raise ValueError('Choose one fixture')
    app = connect(pid, exe)
    root.mkdir(parents=True, exist_ok=True)
    path = root.resolve() / f"sheet-{uuid4().hex}.CATPart"
    doc = app.Documents.Add("Part")
    print("creating", doc.Name, path, flush=True)
    part = doc.Part
    group = part.HybridBodies.Add()
    group.Name = "SheetGeometry"
    factory = part.HybridShapeFactory
    ref = part.CreateReferenceFromObject

    def append(shape, name):
        group.AppendHybridShape(shape)
        shape.Name = name
        part.UpdateObject(shape)
        return shape

    def rectangle(a, b, name, width=20.):
        p = append(factory.AddNewPointCoord(*a), name + "_start")
        q = append(factory.AddNewPointCoord(*b), name + "_end")
        line = append(factory.AddNewLinePtPt(ref(p), ref(q)), name + "_rail")
        direction = factory.AddNewDirectionByCoord(0., 1., 0.)
        return append(factory.AddNewExtrude(ref(line), width, 0., direction), name)

    if zones:
        for prefix, x in (("A", 0.), ("B", 60.), ("C", 120.)):
            span = opening_width if prefix == "A" else 40.
            rectangle((x-5., 0., 0.), (x, 0., 0.), prefix+"West")
            rectangle((x+span, 0., 0.), (x+span+5., 0., 0.), prefix+"East")
            rectangle((x, -5., 0.), (x+span, -5., 0.), prefix+"South", 5.)
            rectangle((x, 20., 0.), (x+span, 20., 0.), prefix+"North", 5.)
        if filled:
            rectangle((0., 0., 0.), (opening_width, 0., 0.), "Reference")
        rectangle((180., 0., 0.), (220., 0., 0.), "D")
    elif frame:
        # Four independent strips. The center at Z=0 is empty. The guide is on a different plane.
        rectangle((-5., 0., 0.), (0., 0., 0.), "West", frame_depth)
        rectangle((40., 0., 0.), (45., 0., 0.), "East", frame_depth)
        rectangle((0., -5., 0.), (40., -5., 0.), "South", 5.)
        rectangle((rail_gap, frame_depth, 0.), (40., frame_depth, 0.), "North", 5.)
        rectangle((0., 0., 5.), (40., 0., 5.), "Guide")
    else:
        floor = rectangle((0., 0., 0.), (40., 0., 0.), "Floor")
        side = rectangle((40., 0., 0.), (40., 0., -15.), "Side")
        height = 9. if variant else 5.
        rectangle((0., 0., height), (40., 0., height), "Roof")
        append(factory.AddNewJoin(ref(floor), ref(side)), "Fold")
    if variant:
        group = group.HybridBodies.Add()
        group.Name = "OtherSurfaces"
        rectangle((0., 0., 15.), (30., 0., 15.), "Roof")
    part.Update()
    if path.exists() or app.ActiveDocument.Name != doc.Name:
        raise RuntimeError("Document or destination changed")
    doc.SaveAs(str(path))
    if not doc.Saved or Path(doc.FullName).resolve() != path:
        raise RuntimeError("Verify the generated sheet before continuing")
    doc.Close()
    path.chmod(stat.S_IREAD)
    print("saved", path.name, sha256(path.read_bytes()).hexdigest(), flush=True)
    return path


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--variant", action="store_true")
    p.add_argument("--pid", type=int, required=True)
    p.add_argument("--exe", type=Path, required=True)
    args = p.parse_args()
    create_sheet(args.pid, args.exe, Path("runs/p2-evaluation"), variant=args.variant)
