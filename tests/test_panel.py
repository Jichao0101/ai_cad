from unittest import TestCase
from unittest.mock import Mock
from ai_cad.bootstrap.assistant import Session, candidates, comparison_text


class PanelTests(TestCase):
    def test_only_current_candidates(self):
        def trial(key):
            return dict(tool="cad.patch_trial",result=dict(artifact=key,status="trial_ready",readback=dict(spec={})))
        rows=candidates(dict(observations=[trial("old"),trial("new")], revision_start=1,
                             comparison={"selected":{"artifact":"new"}}))
        self.assertEqual([(r["key"],r["selected"]) for r in rows],[("new",True)])

    def test_stale_buttons_cannot_touch_artifacts(self):
        session=Session.__new__(Session)
        session.run="active"
        session.engine=Mock()
        session.host=Mock()
        session.engine.query.return_value=dict(wait_id="new",report_id="v2")
        for wait,report in [("old","v2"),("new","v1"),(None,"v2")]:
            with self.assertRaises(ValueError):
                session.respond(dict(run="active",wait=wait,report_id=report))
        session.host.close_preview.assert_not_called()
        session.engine.confirm.assert_not_called()

    def test_signed_comparison(self):
        a=dict(metrics=dict(gap_mm=.002,normal_deg=.01))
        b=dict(metrics=dict(gap_mm=.001,normal_deg=.02))
        text=comparison_text(b,a)
        self.assertIn("-0.001000 mm",text)
        self.assertIn("+0.01000°",text)
