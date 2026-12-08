from production import motion as M


def test_spring_starts_at_zero_overshoots_a_little_and_settles():
    xs = [M.spring(i / 100) for i in range(0, 150)]
    assert xs[0] == 0.0
    assert 1.05 < max(xs) < 1.2            # a visible, not cartoonish, overshoot
    assert abs(M.spring(1.5) - 1) < 0.01


def test_critically_damped_spring_never_overshoots():
    assert max(M.spring(i / 100, damping=1.0) for i in range(300)) <= 1.0


def test_easings_hit_their_ends_and_ease_out_leads():
    for f in (M.ease_out, M.ease_in, M.ease_in_out):
        assert f(0) == 0 and abs(f(1) - 1) < 1e-9 and f(-1) == 0 and f(2) == 1
    assert M.ease_out(0.3) > 0.3 > M.ease_in(0.3)


def test_enter_never_starts_from_nothing_and_fades_in():
    s, a = M.enter(0.0)
    assert s >= 0.5 and a == 0.0
    s, a = M.enter(0.05)
    assert 0 < a < 1
    s, a = M.enter(2.0)
    assert abs(s - 1) < 0.01 and a == 1.0
    s, a = M.enter(-0.1)
    assert a == 0.0


def test_exit_and_stagger_and_ken_burns():
    assert M.exit_(0) == (1.0, 1.0) and M.exit_(0.2) == (0.85, 0.0)
    assert [M.stagger(i) for i in range(3)] == [0.0, 0.075, 0.15]
    assert M.ken_burns(0, 4) == (1.0, 0.0, 0.0)
    z, dx, dy = M.ken_burns(4, 4, pan=(0.02, -0.01))
    assert abs(z - 1.08) < 1e-9 and dx == 0.02 and dy == -0.01
