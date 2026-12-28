"""Read validated templates independently of the working directory."""
from importlib.resources import files
import json


def data(package, name):
    return json.loads(files(package).joinpath(name).read_text(encoding="utf-8"))
