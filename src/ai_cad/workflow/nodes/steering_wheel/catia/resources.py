"""Read validated templates independently of the working directory."""
from importlib.resources import files
import json
import sys


def data(package, name):
    if getattr(sys, "frozen", False):
        from ai_cad import _assets
        return json.loads(_assets.read(package.replace(".", "/")+"/"+name))
    return json.loads(files(package).joinpath(name).read_text(encoding="utf-8"))
