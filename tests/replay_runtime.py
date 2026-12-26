"""Emit sanitized control-flow evidence from synthetic tasks only."""
import json
from tempfile import TemporaryDirectory
from test_runtime import Fixture, TASK, decision


def replay(mode):
    with TemporaryDirectory() as directory:
        fx = Fixture(directory, mode)
        app = fx.app()
        run = app.create(TASK)
        try:
            view = app.advance(run)
        except ConnectionError:
            if mode not in {"lost", "before"}:
                raise
            assert app.query(run)["outcome"] == "pending"
            fx.mode = "normal"
            view = fx.app().advance(run)
        assert view["outcome"] == "review"
        final = fx.app().confirm(run, **decision(view))
        assert final["outcome"] == "accepted"
        return {
            "case": mode,
            "history": [[v["tool"], v["result"]["status"]] for v in view["observations"]],
            "writes": len(fx.receipts()), "queries": len(fx.queries),
            "trace": app.trace(run)
        }


if __name__ == "__main__":
    print(json.dumps([replay(mode) for mode in ("before", "lost", "fail-first")], indent=2))
