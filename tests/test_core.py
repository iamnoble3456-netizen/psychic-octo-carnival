from ingestion import rights_gate
from prep import tasks


def test_gate_holds_youtube():
    assert rights_gate.evaluate({"license": "youtube-cc-by", "attribution": "x"})[0] == "RIGHTS_HOLD"


def test_gate_passes_pexels():
    assert rights_gate.evaluate({"license": "pexels", "attribution": "x"})[0] == "RIGHTS_VERIFIED"


def test_gate_holds_missing_attr():
    assert rights_gate.evaluate({"license": "cc-by", "attribution": ""})[0] == "RIGHTS_HOLD"


def test_validate_rejects_bad(tmp_path):
    p = tmp_path / "r.json"
    p.write_text('{"clip_id":1}')
    assert tasks.validate_analyze(p)
