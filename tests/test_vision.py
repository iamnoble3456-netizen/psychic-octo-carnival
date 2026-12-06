import base64

from review import vision, watcher

IMG = base64.b64encode(b"\xff\xd8\xff\xe0fakejpg").decode()


def test_gemini_answer_is_used_and_labelled(monkeypatch):
    monkeypatch.setattr(vision, "gemini", lambda images, prompt, model=None: {"ok": True, "_model": "gemini:x"})
    called = []
    v = vision.ask([IMG], "q", local=lambda *a: called.append(1) or {"ok": False})
    assert v == {"ok": True, "_model": "gemini:x"} and not called


def test_falls_back_to_local_when_gemini_gives_nothing(monkeypatch):
    monkeypatch.setattr(vision, "gemini", lambda images, prompt, model=None: None)
    v = vision.ask([IMG], "q", local=lambda images, prompt, keep: {"ok": False})
    assert v["ok"] is False and v["_model"].startswith("local:")


def test_no_key_means_no_gemini_call(monkeypatch):
    monkeypatch.setattr(vision.S, "key", lambda name: None)
    assert vision.gemini([IMG], "q") is None


def test_watcher_ask_goes_through_gemini_first(monkeypatch):
    monkeypatch.setattr(vision, "gemini", lambda images, prompt, model=None: {"first_frame": 2, "_model": "gemini:x"})
    monkeypatch.setattr(watcher, "ask_local", lambda *a: (_ for _ in ()).throw(AssertionError("local used")))
    assert watcher.ask([IMG], "q")["first_frame"] == 2


def test_parse_tolerates_fences_and_prose():
    assert vision._parse('```json\n{"a": 1}\n```') == {"a": 1}
    assert vision._parse('Sure: {"a": 2} done') == {"a": 2}
    assert vision._parse("no json") is None


def test_breaker_skips_gemini_after_repeated_misses(monkeypatch):
    calls = []
    monkeypatch.setattr(vision.S, "key", lambda name: "k")
    monkeypatch.setattr(vision, "_gemini_one", lambda *a, **k: calls.append(1) or None)
    monkeypatch.setattr(vision, "_state", {"misses": 0, "skip_until": 0.0})
    for _ in range(vision.BREAK_AFTER):
        assert vision.gemini([IMG], "q") is None
    n = len(calls)
    assert vision.gemini([IMG], "q") is None and len(calls) == n          # skipped while the breaker is open
