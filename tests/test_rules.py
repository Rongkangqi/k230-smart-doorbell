from edge.rules import Policy

QUIET = {
    "motion": False,
    "dark": False,
    "stable": True,
    "changed": False,
    "clear": True,
    "calibrated": True,
}
BOX = dict(QUIET, changed=True, clear=False)


def run(timeline, dedicated=False):
    policy = Policy()
    return [
        (t, k)
        for t, labels, scene in timeline
        for k in policy.evaluate(t, set(labels), scene, 5, dedicated)
    ]


def test_spike_and_reappearance():
    assert run([(0, ["person"], QUIET), (0.5, [], QUIET), (2, [], QUIET)]) == []
    times = [0, 0.6, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    assert run([(t, ["person"], QUIET) for t in times]) == [
        (0.6, "person"),
        (5, "linger"),
    ]


def test_pet_and_person_are_independent():
    assert run([(t, ["person", "cat", "dog"], QUIET) for t in (0, 0.5, 0.8)]) == [
        (0.5, "person"),
        (0.5, "pet"),
    ]


def test_light_blockage_is_not_motion_forever():
    assert run([(t, [], dict(QUIET, dark=True, motion=True)) for t in range(15)]) == [
        (0, "motion"),
        (12, "dark"),
    ]


def test_no_parcel_without_visitor():
    assert run([(t, [], BOX) for t in range(20)]) == []


def test_parcel_removed_once():
    steps = (
        [(0, ["person"], QUIET)]
        + [(t, [], BOX) for t in range(2, 10)]
        + [(t, [], QUIET) for t in range(10, 20)]
    )
    assert run(steps) == [(8, "left"), (16, "removed")]


def test_dedicated_model_and_occlusion():
    steps = [(t, ["parcel"], BOX) for t in range(8)]
    steps.extend((t, [], dict(QUIET, stable=False)) for t in range(8, 18))
    assert run(steps, True) == [(5, "parcel")]
