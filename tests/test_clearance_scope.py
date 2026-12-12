"""完整结果Body不能被最后一个镜像半体替代。"""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from ai_cad.steering_wheel import clearance


class ClearanceScopeTests(unittest.TestCase):
    def test_incomplete_or_inconsistent_closest_points_are_not_reported(self):
        for point in ([],[0,0],[True,0,0],[0,0,float('nan')],[1,0,0]):
            with self.subTest(point=point),self.assertRaises(ValueError):
                clearance.closest_pair(0,[0,0,0],point)

    def test_default_reference_is_whole_body_not_last_feature(self):
        docs=[MagicMock(),MagicMock()]
        for i,doc in enumerate(docs):
            body=doc.Part.MainBody;body.Name='Body'+str(i);body.Shapes.Count=3
            doc.Part.CreateReferenceFromObject.side_effect=lambda feature:feature
        app=MagicMock();app.Documents.NewFrom.side_effect=docs
        measured=docs[0].GetWorkbench.return_value.GetMeasurable.return_value
        measured.GetMinimumDistance.return_value=0.
        with patch('win32com.client.VARIANT',return_value=SimpleNamespace(value=[0.]*9)):
            result=clearance.measure(app,'first.CATPart','second.CATPart')
        docs[0].GetWorkbench.return_value.GetMeasurable.assert_called_once_with(docs[0].Part.MainBody)
        measured.GetMinimumDistance.assert_called_once_with(docs[1].Part.MainBody)
        self.assertEqual(result['first_object']['scope'],'whole_body')
        app.Documents.Open.assert_not_called()
        for doc in docs:
            doc.Part.MainBody.Shapes.Item.assert_not_called()
            doc.Close.assert_called_once()
