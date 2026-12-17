"""Cross-check the design task draft against the live flow and existing inventories."""
import csv
import json
import math
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MIG = ROOT / "migration"


def numbers(spec):
    for part in spec.split(","):
        ends = part.split("–")
        yield from range(int(ends[0]), int(ends[-1]) + 1)


class DesignTasks(unittest.TestCase):
    def test_task_and_source_coverage(self):
        rows = [tuple(x.strip() for x in line.split("|")[1:-1])
                for line in (MIG / "design-tasks.md").read_text("utf-8-sig").splitlines()
                if line.startswith("| ") and line[2] in "0123456789KQ"]
        steps = [r for r in rows if len(r) == 6]
        for row in steps:
            self.assertTrue(all(row), row)
        flow = json.loads((ROOT / "src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json").read_text("utf8"))
        names = {r[2]: r[0] for r in steps}
        self.assertEqual([(r[0], r[2]) for r in steps],
                         [(f"{i:02}", s["id"]) for i, s in enumerate(flow["steps"], 1)])
        checks = {r[0]: set(numbers(r[1])) for r in rows if r[0][0] in "KQ"}
        self.assertEqual(set(checks), {"K80", "K90"} | {f"Q0{i}" for i in range(1, 9)})
        sources = json.loads((MIG / "design-derivation-index.json").read_text("utf8"))["sources"]
        self.assertEqual(set(sources), {f"{i:04}" for i in range(1, 149)})
        for key, src in sources.items():
            if src["related_steps"]:
                self.assertTrue(set(src["related_steps"]) <= names.keys(), key)
            else:
                self.assertIn(int(key), checks[src["audit_target"]], key)
        with (MIG / "parameter-register.csv").open(encoding="utf-8-sig", newline="") as f:
            details = {int(r[1].split()[0]): r for r in csv.reader(f)
                       if r[0] == "特征参数明细" and r[6] != "引用、容器或结果"}
        seen = []
        for row in rows:
            if len(row) != 8 or not row[0][0].isdigit():
                continue
            spec, tasks, role, status, scope, source, reason, implementation = row
            self.assertIn(role, {"固定", "只读", "计算", "搜索"})
            self.assertTrue(source and reason)
            targets = set(tasks.split(","))
            matched = set()
            for line in numbers(spec):
                seen.append(line)
                self.assertEqual(details[line][9:], [role,status,scope,source,reason,implementation])
                src = sources[details[line][1].split("步")[1]]
                allowed = {names[s] for s in src["related_steps"]} or {src["audit_target"]}
                self.assertEqual(len(targets & allowed), 1, (line, targets, allowed))
                matched.update(targets & allowed)
            self.assertEqual(targets, matched, spec)
        self.assertCountEqual(seen, list(details))

    def test_sketch_roles_persist_without_promoting_sample_drivers(self):
        from tools import classify_armature_parameters as reg
        from ai_cad.engineering_report import design_lines
        table, _ = reg.source_review((MIG/'design-tasks.md').read_text('utf8'))
        evidence = json.loads((MIG/'g3-sketch-roles.json').read_text('utf8'))
        original, g3 = evidence['original'], evidence['g3']
        self.assertEqual(len(original), 19)
        self.assertEqual({i for i, v in original.items() if v['mode']}, {'107','121','122','131','132'})
        for i, source in original.items():
            self.assertEqual(source['status'], 0)
            role = '只读' if source['mode'] else '固定'
            status = '已实现' if source['mode'] and i != '132' else '跳过'
            self.assertEqual((table[int(i)][0], table[int(i)][-1]), (role, status))
            for stage in ('before','after'):
                item = g3[stage][i]
                if i == '132':
                    self.assertNotIn('value', item)
                    self.assertEqual(item['missing'], '标记.1')
                    continue
                self.assertEqual(item['mode'], source['mode'])
                self.assertEqual(item['unit'], source['unit'])
                self.assertAlmostEqual(item['value'], g3['before'][i]['value'], places=6)
                if not item['mode']:
                    self.assertAlmostEqual(item['value'], source['value'], places=6)
        lines = list(design_lines([{'sketch_roles':g3['after']}]))
        self.assertTrue(any('偏移.481' in s and '仅供对比' in s for s in lines))

    def test_sketch_measurement_rejects_invalid_constraints(self):
        from unittest.mock import Mock
        from ai_cad.steering_wheel.sketch_roles import read_constraint, origin_distance
        sk = Mock()
        c = sk.Constraints.Item.return_value
        c.Type = 1
        for c.Mode, c.Status, c.Dimension.Value, target in (
                (0,0,10,None), (1,0,10,10), (1,1,10,None), (1,0,math.nan,None), (0,0,11,10)):
            with self.assertRaises(ValueError):
                read_constraint(sk, 'offset', target)
        self.assertAlmostEqual(origin_distance((0,3),(4,0)), 2.4)
        with self.assertRaises(ValueError):
            origin_distance((1,1),(1,1))

    def test_source_gate_and_regeneration(self):
        from tools import classify_armature_parameters as reg
        text = (MIG/'design-tasks.md').read_text(encoding='utf8')
        details, checks = reg.source_review(text)
        self.assertEqual(len(details),151)
        self.assertEqual(set(checks),{f'Q{i:02}' for i in range(1,9)})
        with reg.DEST.open(encoding='utf-8-sig',newline='') as stream:
            rows=list(csv.reader(stream))[1:]
        self.assertEqual([list(r) for r in reg.audited_rows((r[:9] for r in rows),text)],rows)
        for i in (61,63):
            self.assertEqual(details[i][:2],('固定','依据明确'))
        self.assertNotEqual(details[61],details[76])
        self.assertEqual(details[93][1],'来源冲突')
        from collections import Counter
        self.assertEqual(Counter(row[1] for row in details.values()),
                         {'依据明确':82,'依据缺失':60,'来源冲突':9})
        self.assertEqual(Counter((r[2], r[0]) for r in details.values() if r[1]=='依据明确'),
                         {('设计取值','固定'):38, ('设计取值','只读'):6, ('设计取值','计算'):20,
                          ('技术方法','固定'):2, ('技术方法','计算'):14, ('技术方法','搜索'):2})
        self.assertEqual({n for n,r in details.items() if r[2]=='技术方法'},
                         {31,44,45,137,138,140,141,142,143,168,187,237,240,241,244,247,248,251})
        for i in (53,54,55,111,214,*range(73,82),*range(84,93)):
            self.assertEqual(details[i][-1],'已实现')
        row=next(l for l in text.splitlines() if l.startswith('| 93–97 |'))
        for replacement in (row.replace('跳过','已实现'),row+'\n'+row,row.replace('来源冲突','待查')):
            with self.assertRaises(ValueError):
                reg.source_review(text.replace(row,replacement))

    def test_g3_section_frame_and_open_offset_chain(self):
        sample = json.loads((MIG / "g3-section-placement.json").read_text("utf8"))
        lineage = json.loads((MIG / "g3-wheel-fill-acceptance.json").read_text("utf8"))["lineage"]
        self.assertEqual(sample["state_sha256"], lineage["state_sha256"])
        for clock in ("12", "6", "9"):
            frame = sample["sketch_frames"][clock]
            self.assertEqual(len(frame), 9)
            axes = ("origin_mm", "y" if clock == "9" else "x", "z")
            for i, axis in enumerate(axes):
                self.assertLess(math.dist(frame[3*i:3*i+3], sample["origin"][axis]), 1e-7)
        points = sample["section12_endpoints_mm"]
        self.assertEqual(len(points), 10)
        loose = []
        for name, p in points.items():
            others = [q for key, q in points.items() if key != name]
            matches = sum(math.dist(p, q) <= sample["endpoint_tolerance_mm"] for q in others)
            self.assertLessEqual(matches, 1)
            if not matches:
                loose.append(name)
        self.assertCountEqual(loose, ["Section12Source2.end", "Section12Source5.start"])
        self.assertCountEqual(loose, sample["unpaired"])
        self.assertAlmostEqual(math.dist(*(points[key] for key in loose)), sample["gap_mm"])
        self.assertAlmostEqual(sample["gap_mm"], 3.030018, places=6)

        # Walk the entire measured component, without assuming CATIA edge order.
        full = sample["full_intersection"]
        for clock, size in (("12", 6), ("6", 7)):
            group = full[clock]
            segments = group["endpoints_mm"]
            self.assertEqual(len(segments), size)
            selected = {str(i) for i in group["selected"].values()}
            self.assertEqual(len(selected), 5)
            self.assertEqual(set(segments) - selected, set(group["extra_lengths_mm"]))
            start = next(iter(selected))
            current, end = start, 1
            visited = set()
            while current not in visited:
                visited.add(current)
                point = segments[current][end]
                hits = [(key, i) for key, pair in segments.items() if key != current
                        for i, p in enumerate(pair) if math.dist(point, p) <= sample["endpoint_tolerance_mm"]]
                self.assertEqual(len(hits), 1)
                current, entry = hits[0]
                end = 1 - entry
            self.assertEqual((current, end), (start, 1))
            self.assertEqual(visited, set(segments))

    def test_g3_closed_loop_does_not_define_an_exact_ellipse(self):
        """Any conic through the six junctions requires a singular design matrix."""
        data = json.loads((MIG / "g3-section-placement.json").read_text("utf8"))
        basis = data["origin"]
        segments = data["full_intersection"]["12"]["endpoints_mm"]
        points = []
        for first, _ in segments.values():
            delta = [x - o for x, o in zip(first, basis["origin_mm"])]
            points.append([sum(d * u for d, u in zip(delta, basis[k])) for k in ("x", "z")])
        # Translation and uniform scaling only condition the test, never define C12.
        center = [sum(c) / len(c) for c in zip(*points)]
        scale = max(abs(x - y) for p in points for x, y in zip(p, center))
        rows = []
        for i, p in enumerate(points):
            u, v = [(x - y) / scale for x, y in zip(p, center)]
            rows.append([u*u, u*v, v*v, u, v, 1] + [float(i == j) for j in range(6)])
        original = [row[:6] for row in rows]
        for k in range(6):
            pivot = max(range(k, 6), key=lambda j: abs(rows[j][k]))
            rows[k], rows[pivot] = rows[pivot], rows[k]
            self.assertGreater(abs(rows[k][k]), 1e-12)
            rows[k] = [x / rows[k][k] for x in rows[k]]
            for j in range(6):
                if j != k:
                    rows[j] = [x - rows[j][k]*y for x, y in zip(rows[j], rows[k])]
        inverse = [row[6:] for row in rows]
        for i, row in enumerate(original):
            for j, col in enumerate(zip(*inverse)):
                self.assertAlmostEqual(sum(x*y for x, y in zip(row, col)), float(i == j), places=9)
        # If each local coordinate changes by <= tol, the normalized row
        # perturbation is bounded by 3*(2e + e²) + 2e, since |u|,|v| <= 1.
        e = data["endpoint_tolerance_mm"] / scale
        inverse_norm = max(sum(map(abs, row)) for row in inverse)
        self.assertLess(inverse_norm * (8*e + 3*e*e), 1)
