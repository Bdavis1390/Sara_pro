import json
from pathlib import Path


PACKAGE = Path(__file__).resolve().parents[1]
EXAMPLE = PACKAGE / "examples" / "manifest.json"


def example_manifest():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def write_manifest(tmp_path, data):
    source = PACKAGE / "examples" / "synthetic_values.json"
    (tmp_path / "synthetic_values.json").write_bytes(source.read_bytes())
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data, allow_nan=True), encoding="utf-8")
    return path
