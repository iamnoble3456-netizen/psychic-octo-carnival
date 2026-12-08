import copy
import re
from pathlib import Path

import pytest

from production import diagram as DG, niche_a2_long as L

SRC = Path(DG.__file__).read_text(encoding="utf-8")


def test_no_latex_anywhere():
    """Every word is manim Text in the chalk font: no Tex / MathTex, so no LaTeX install is ever needed."""
    code = re.sub(r'""".*?"""', "", SRC, flags=re.S)                     # the docstring may name them
    code = re.sub(r"#.*", "", code)
    assert not re.search(r"\b\w*Tex(?!t)\w*", code), "diagram.py must not use Tex / MathTex"   # Text is fine
    assert "M.Text(" in code and "font=FONT" in code


def test_numbers_must_be_said_in_a_sourced_fact_line():
    bars = {"kind": "bars", "unit": "%", "bars": [{"label": "Adults", "value": 19}, {"label": "Teens", "value": 32}]}
    said = ["About 19 percent of adults and 32 percent of teens had one in a year."]
    assert DG.problems(bars, said, 2) == []
    assert any("'32'" in b for b in DG.problems(bars, ["About 19 percent of adults had one."], 2))
    assert any("fact line" in b for b in DG.problems(bars, [], 2))              # data needs a source
    flow = {"kind": "flow", "boxes": ["Worry", "Stress hormones", "Racing heart"]}
    assert DG.problems(flow, [], 2) == []                                     # no numbers: an explanation, no fact needed
    assert DG.problems({"kind": "pie"}, [], 1)
    assert DG.problems({"kind": "scale", "left": "a", "right": "b", "heavier": "up"}, [], 1)
    assert DG.problems({"kind": "flow", "boxes": ["x" * 40, "y"]}, [], 1)       # too long for the board


def test_steps_and_at():
    venn = {"kind": "venn", "left": "Anxiety", "right": "Stress", "both": "racing heart", "left_notes": ["future worry"]}
    assert DG.steps(venn) == 4
    assert DG.problems(venn, [], 3, at=[0, 0, 1, 2]) == []
    assert DG.problems(venn, [], 3, at=[0, 1])                                # one per step
    assert DG.problems(venn, [], 3, at=[0, 2, 1, 2])                          # in order
    assert DG.problems(venn, [], 3, at=[0, 1, 2, 3])                          # a line that does not exist


def test_steps_on_one_line_follow_each_other_and_frames_hold_at_the_end():
    assert DG.appear_times([1.0, 1.0, 1.2, 5.0]) == [1.0, 2.0, 3.0, 5.0]
    m = {"frames": 90, "fps": 30, "marks": [0, 30, 60]}
    ap = [1.0, 2.0, 4.0]
    assert DG.frame_index(m, ap, 0.5) == -1
    assert DG.frame_index(m, ap, 1.5) == 15
    assert DG.frame_index(m, ap, 3.5) == 59                                   # step 2 done, waits for step 3
    assert DG.frame_index(m, ap, 99.0) == 89                                  # the finished diagram stays


def test_diagram_scene_in_a_script():
    base = L.load_script("anxiety-stress")
    assert L.style(base) >= 2
    i = next(k for k, s in enumerate(base["scenes"]) if s["type"] == "talk")
    def with_dia(dg, at=None, style=2):
        sc = copy.deepcopy(base)
        sc["style"] = style
        s = sc["scenes"][i]
        s.pop("at", None)
        s.update(type="diagram", diagram=dg)
        if at is not None:
            s["at"] = at
        return [b for b in L.validate_script(sc) if f"scene {i + 1}" in b or "diagram" in b]
    flow = {"kind": "flow", "boxes": ["Worry", "Stress hormones", "Racing heart"]}
    assert with_dia(flow) == []
    assert with_dia(flow, style=1)                                            # dark-traits style never gets diagrams
    assert with_dia({"kind": "flow", "boxes": ["Worry", "17 hormones"]})      # a number nobody said
    assert with_dia(flow, at=[0])


def test_paint_shows_the_drawn_frames(tmp_path, monkeypatch):
    pytest.importorskip("manim")
    monkeypatch.setattr(DG, "CACHE", tmp_path)
    d = DG.render({"kind": "flow", "boxes": ["Worry", "Racing heart"]}, log=lambda *_: None)
    m = DG.meta(d)
    assert m["marks"] == [0, 30] and m["frames"] == 60 and m["size"] == [DG.DIA_W, DG.DIA_H]
    first, last = DG.frame(str(d), 0), DG.frame(str(d), 59)
    assert first.size == (DG.DIA_W, DG.DIA_H)
    assert last.getpixel((5, 5))[3] == 0                                     # transparent: the board shows through
    assert last.getchannel("A").getbbox()                                     # something is drawn
    assert DG.render({"kind": "flow", "boxes": ["Worry", "Racing heart"]}) == d   # cached
    from PIL import Image
    s = {"type": "diagram", "start": 0.0, "end": 5.0, "dia_dir": str(d),
         "lines": [{"say": "a.", "start": 0.0}, {"say": "b.", "start": 2.5}]}
    im0 = Image.new("RGB", (L.W, L.H), L.BOARD_RGB); L.paint(im0, s, {}, 0.0)
    im1 = Image.new("RGB", (L.W, L.H), L.BOARD_RGB); L.paint(im1, s, {}, 4.0)
    blank = Image.new("RGB", (L.W, L.H), L.BOARD_RGB)
    assert im1.tobytes() != blank.tobytes() and im0.tobytes() != im1.tobytes()
    assert L.items(s, L.PANEL)[0][0] == "dia" and L.line_target(s, 0) == "dia"
