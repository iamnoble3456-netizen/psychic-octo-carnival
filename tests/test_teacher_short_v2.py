from PIL import Image

from production import diffshort as D, teacher


def test_v2_teacher_draws_with_mouths_blinks_and_stays_under_the_captions():
    H, W = 1920, 1080
    def top(**kw):
        im = Image.new("RGB", (W, H), (0, 0, 0))
        args = dict(pose="idle", vis="rest", mirror=False, cx=440, t=5.0, age=5.0, walk=1.0, lvl=0.0, frame_h=H)
        args.update(kw)
        teacher.draw2(im, **args)
        box = im.getbbox()
        return im, box
    im, box = top()
    assert box and box[3] == H                                               # he stands on the bottom edge
    assert box[1] >= 1240                                                    # hair under the lowest caption line (looked at 2026-12-07)
    _, punch = top(pose="shock", age=0.0, lvl=1.2, walk=0.5)                 # punch + hop + loud: the highest he ever gets
    assert punch[1] >= 1180
    a, _ = top(vis="a")
    assert a.tobytes() != im.tobytes()                                       # the mouth changes
    b, _ = top(blink=1.0)
    assert b.tobytes() != im.tobytes()                                       # he blinks
    assert teacher.V2_POSE["point"] == "point_up"                            # cards are above him in a Short


def test_v2_is_on_since_the_human_approved_the_samples():
    assert D.TEACHER_V2 is True
