"""G244 (wave-2 audit M3, 17 Dec 2026): the sell rules' published source text cites the decision register rows that
decide them today (D21, AD11, D22a, D22b, D22d + D125, D22f), never the old 'PROJECT_MASTER.md D21-D22' record."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "engine" / "config" / "model.json"
REGISTER = ROOT / "plan" / "Decision_Register.md"
CITED = ("D21", "AD11", "D22a", "D22b", "D22d", "D125", "D22f")


def _source():
    return json.loads(MODEL.read_text(encoding="utf-8"))["sell_rules"]["source"]


def test_sell_rules_source_cites_the_register_rows():
    src = _source()
    assert "PROJECT_MASTER" not in src
    assert "plan/Decision_Register.md" in src
    for row in CITED:
        assert re.search(rf"\b{row}\b", src), row


def test_every_cited_row_exists_in_the_register():
    reg = REGISTER.read_text(encoding="utf-8")
    for row in CITED:
        assert re.search(rf"^\| {row} \|", reg, re.M), row


def test_the_source_text_is_published_on_latest_json():
    import sys
    sys.path.insert(0, str(ROOT / "engine"))
    from decision import latest21
    model = json.loads(MODEL.read_text(encoding="utf-8"))
    assert latest21.sell_rules(model)["source"] == _source()
    assert "D125" in latest21.sell_rules(model)["source"]
