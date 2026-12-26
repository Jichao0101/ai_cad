from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from ai_cad.backends.catia.geometry import sample_borders


class SampleBorders(TestCase):
    def test_large_selection_is_bounded(self):
        sel = Mock(Count2=0)
        sel.Search.side_effect = lambda query: setattr(sel, "Count2", 2988)
        sel.Item2.return_value.Reference.DisplayName = "Unresolved"
        result = sample_borders(SimpleNamespace(Selection=sel, GetWorkbench=Mock()), object(), 48)
        self.assertEqual(result["inspected"], 48)
        self.assertFalse(result["complete"])
        self.assertEqual(result["edges"], [])
        self.assertEqual([c.args[0] for c in sel.Item2.call_args_list][::47], [1, 2988])
        sel.Clear.assert_called_once()

    def test_existing_selection_untouched(self):
        sel = Mock(Count2=1)
        with self.assertRaises(RuntimeError):
            sample_borders(SimpleNamespace(Selection=sel), object(), 2)
        sel.Clear.assert_not_called()
