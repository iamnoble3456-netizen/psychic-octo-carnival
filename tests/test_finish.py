import numpy as np

from production import finish


def test_grade_keeps_black_white_and_centre_and_darkens_corners():
    a = np.full((90, 160, 3), 128, dtype="uint8")
    g = finish.grade(a)
    assert abs(int(g[45, 80, 0]) - 128) <= 2                      # mid grey stays put in the centre
    assert g[0, 0, 0] < g[45, 80, 0]                              # corners darker (vignette)
    assert finish.grade(np.zeros((4, 4, 3), "uint8")).max() == 0
    w = finish.grade(np.full((40, 40, 3), 255, "uint8"))
    assert w[20, 20].min() >= 250


def test_contrast_and_saturation_go_the_right_way():
    lut = finish._lut()
    assert lut[64] < 64 and lut[192] > 192 and lut[0] == 0 and lut[255] == 255
    a = np.zeros((40, 40, 3), "uint8"); a[...] = (200, 80, 80)
    g = finish.grade(a)[20, 20].astype(int)
    assert g[0] - g[1] > 120                                      # more colour, not less


def test_on_since_the_human_picked_it():
    assert finish.ENABLED is True
