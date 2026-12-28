import ast
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase, mock
import time

from ai_cad.application.assistant import Tasks
from clients.assistant import Client


class ServiceTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.session=mock.Mock(root=self.root)
        self.first=dict(review=True,wait="w1",report_id="r1",run="run1",rows=[dict(key="a",ready=True)])
        self.session.start.return_value=self.first
        self.tasks=Tasks(lambda _:self.session,nullcontext,self.root,True)
        self.cli=Client.__new__(Client)
        self.cli.call=self.tasks.request

    def finish(self):
        for _ in range(300):
            v=self.cli.call("query")
            if v["status"]!="running":
                return v
            time.sleep(.01)
        self.fail("task timeout")

    def test_design_output_is_optional_and_only_on_the_bound_task(self):
        self.session.prepare_design.return_value=dict(binding="bind",text="roles")
        self.session.design.accept.return_value=self.first
        task=self.cli.call("create",mode="design",text="构建骨架",value=["A","B"])["task"]
        self.assertEqual(self.finish()["status"],"binding")
        request=dict(task=task,binding="bind",choices={},shared_mm=True)
        for invalid in ("relative",str(self.root/"missing"),42):
            with self.assertRaises(ValueError):
                self.cli.call("bind",**request,output_directory=invalid)
        self.session.design.accept.assert_not_called()
        self.cli.call("bind",**request,output_directory=str(self.root))
        self.assertEqual(self.finish()["status"],"review")
        self.session.design.accept.assert_called_once_with({},self.root.resolve())

    def test_busy_stale_and_shared_decision(self):
        release=Event()
        self.addCleanup(release.set)
        self.session.start.side_effect=lambda text: self.first if release.wait(5) else None
        task=self.tasks.request("create",mode="study",text="test")["task"]
        with self.assertRaises(ValueError):
            self.cli.call("create",mode="study",text="again")
        release.set()
        self.assertEqual(self.finish()["status"],"review")
        second=dict(self.first,wait="w2",report_id="r2")
        self.session.respond.return_value=second
        self.cli.review("revise",task,self.first,text="edit")
        self.assertEqual(self.finish()["messages"][-1],second)
        for action in ("confirm","preview","revise","reject"):
            with self.assertRaises(ValueError):
                self.cli.review(action,task,self.first)
        self.session.respond.return_value=dict(text="ok")
        self.cli.review("confirm",task,second)
        self.assertEqual(self.finish()["status"],"done")
        self.assertEqual(self.session.respond.call_count,2)
        with self.assertRaises(ValueError):
            self.cli.review("confirm",task,second)

    def test_restart_does_not_replay_pending_review(self):
        task=self.cli.call("create",mode="study",text="test")["task"]
        self.assertEqual(self.finish()["status"],"review")
        factory=mock.Mock()
        restarted=Tasks(factory,nullcontext,self.root)
        state=restarted.request("query",task=task)
        self.assertEqual(state["status"],"isolated")
        with self.assertRaises(ValueError):
            restarted.request("confirm",task=task,**self.first)
        factory.assert_not_called()

    def test_study_isolation(self):
        for study,value in [(False,None),(True,"client.CATPart")]:
            tasks=Tasks(mock.Mock(),nullcontext,self.root,study)
            with self.assertRaises(ValueError):
                tasks.request("create",mode="study",value=value,text="test")
        self.assertFalse((self.root/"latest.json").exists())

    def test_dependency_direction(self):
        root=Path(__file__).resolve().parents[1]
        for base in ("clients","src/ai_cad"):
            for path in (root/base).rglob("*.py"):
                for node in ast.walk(ast.parse(path.read_text(encoding="utf8"))):
                    if not isinstance(node,(ast.Import,ast.ImportFrom)):
                        continue
                    names=[node.module or ""] if isinstance(node,ast.ImportFrom) else [a.name for a in node.names]
                    for name in names:
                        if base=="clients":
                            self.assertFalse(name.startswith(("tools.","ai_cad.bootstrap","ai_cad.backends",
                                "ai_cad.agent","ai_cad.workflow","ai_cad.application","ai_cad.core")),path)
                        elif path.name!="service.py":
                            self.assertFalse(name.startswith("tools.evaluation"),path)
