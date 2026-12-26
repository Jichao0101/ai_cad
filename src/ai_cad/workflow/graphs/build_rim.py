"""Build dependency references only. Input values and test presets stay outside the graph."""
from ai_cad.domain.steering_wheel.material_stack import LAYERS
from ai_cad.domain.steering_wheel.rim_placement import HEIGHTS, OVERRIDE

ROUTE = (("gap", "cad.projected_gap"), ("origin", "cad.local_origin"), ("axes", "cad.local_axes"),
         ("rim", "cad.half_rim"), ("crossings", "cad.rim_crossings"), ("stations", "cad.rim_stations"),
         ("trim", "cad.rim_trim"), ("sections", "cad.rim_sections"))


def steps(route=ROUTE, *, placement=False, sources=False, material=False, explicit_center=False):
    if tuple(route) != ROUTE[:len(route)] or ((placement or sources or material) and tuple(route) != ROUTE):
        raise ValueError("Expected a continuous route")
    if (sources and not placement) or (material and not sources):
        raise ValueError("Missing section dependency")
    chain = [(step, tool, ()) for step, tool in route]
    if placement:
        chain.append(("placement", "cad.rim_placement", OVERRIDE + HEIGHTS if explicit_center else HEIGHTS))
    if sources:
        chain.append(("sources", "cad.section_sources", ()))
    if material:
        chain.append(("material", "cad.twelve_material", LAYERS))
    previous = "offset"
    for step, tool, fields in chain:
        args = {k: {"parameter": k} for k in fields}
        args.update(parent={"from": previous, "field": "artifact"}, surface="skin")
        yield dict(id=step, tool=tool, expect="artifact", args=args)
        previous = step
