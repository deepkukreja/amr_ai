import pytest

from scripts.training.run_truck_region_pilot import region_views, select_region_cutoff


def test_fixed_views_keep_partial_crops_inside_detector_box():
    full, left, right, top, bottom = region_views((.2, .1, .8, .9))
    assert full == (.2, .1, .8, .9)
    assert left == pytest.approx((.2, .1, .56, .9))
    assert right == pytest.approx((.44, .1, .8, .9))
    assert top == pytest.approx((.2, .1, .8, .58))
    assert bottom == pytest.approx((.2, .42, .8, .9))


def test_threshold_keeps_all_tuning_trucks_even_with_useful_veto():
    assert select_region_cutoff([(True, True, .39), (False, True, .31)]) == .35
    assert select_region_cutoff([(True, True, .31), (False, True, .28)]) is None
