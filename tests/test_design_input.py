from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from ai_cad.agent.design_request import intent
from ai_cad.domain.steering_wheel.design import ROLES,bind,suggest,verify_geometry
from ai_cad.backends.catia.source_set import Sources


class Intake(unittest.TestCase):
    def test_disambiguate_sources_and_exact_roles(self):
        rows=[dict(source="main",path=[dict(name=r)]) for r in ROLES]
        rows[-1]["source"]="switch"
        ids=suggest(rows)
        self.assertEqual(set(bind(rows,ids,{"main","switch"})),set(ROLES))
        rows.append(dict(source="switch",path=[dict(name="A面")]))
        self.assertNotIn("A面",suggest(rows))
        for change in [{"A面":ids["管柱轴线"]},{"A面":True},{"A面":-1}]:
            with self.assertRaises(ValueError):
                bind(rows,{**ids,**change},{"main","switch"})
        with self.assertRaises(ValueError):
            bind(rows,ids,{"main","switch","unused"})
        for row in rows:row["source"]="switch"
        rows.append(dict(source="main",path=[dict(name="other")]))
        self.assertEqual(suggest(rows),{})

    def test_stale_source(self):
        with TemporaryDirectory() as temp:
            path=Path(temp)/"piece.CATPart"
            path.write_bytes(b"original")
            files=Sources(Mock(),Path(temp),[str(path)])
            files.verify()
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                files.verify()

    def test_explicit_and_semantic_goals(self):
        self.assertEqual(intent("辐板厚度为9.0毫米")["parameters"],{"baffle_thickness_mm":9})
        self.assertEqual(intent("辐板太厚了，薄一点")["action"],"thin_baffle")
        self.assertEqual(intent("尽可能填满方向盘")["action"],"fill")
        self.assertEqual(intent("不要构建")["action"],"clarify")
        self.assertEqual(intent("构建方向盘，未知宽度 6")["action"],"clarify")
        self.assertRaises(ValueError,intent,"辐板厚度为9厘米")

    def test_model_is_advisory(self):
        def request(messages):
            return {"action":"build","parameters":{"baffle_thickness_mm":9}}
        self.assertEqual(intent("把辐板改到9毫米",request)["origin"],"model")
        for text in ("9点截面","生成骨架","厚度8毫米"):
            self.assertRaises(ValueError,intent,text,request)

    def test_invalid_family(self):
        with self.assertRaises(ValueError):
            verify_geometry({k:dict(family="surface") for k in ROLES})
