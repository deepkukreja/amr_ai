from scripts.training.run_truck_presence_pilot import select_presence_cutoff


def test_presence_tuning_retains_every_known_truck_and_prefers_conservative_cutoff():
    tuning = [
        (True, True, .33),
        (False, True, .14),
        (False, False, .22),
        (False, True, .18),
    ]
    assert select_presence_cutoff(tuning) == .20


def test_presence_veto_stays_off_when_it_would_remove_a_truck():
    tuning = [(True, True, .05), (False, True, .08)]
    assert select_presence_cutoff(tuning) is None
