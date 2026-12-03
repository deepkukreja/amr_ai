from scripts.training.run_truck_confusion_pilot import choose_rejection_threshold, reject_truck


def test_tuning_prefers_a_threshold_that_retains_all_known_trucks():
    labels = ["truck", "car", "autorickshaw"]
    decisions = [("car", .82), ("car", .88), ("autorickshaw", .76)]
    threshold = choose_rejection_threshold(labels, decisions)
    assert threshold == .85
    assert reject_truck(decisions[1], threshold)
    assert not reject_truck(decisions[0], threshold)


def test_gate_stays_off_when_no_threshold_preserves_true_trucks():
    labels = ["truck", "car", "autorickshaw"]
    decisions = [("autorickshaw", .99), ("car", .96), ("autorickshaw", .95)]
    assert choose_rejection_threshold(labels, decisions) is None
    assert not reject_truck(("car", 1.), None)
    assert not reject_truck(("truck", .99), .65)
