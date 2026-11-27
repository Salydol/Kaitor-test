import pytest

from app.weights import Item, WeightError, rebalance


def test_even_split_sums_to_100():
    r = rebalance([Item(k, 0, False, True) for k in range(3)])
    assert sorted(r.values()) == [33, 33, 34] and sum(r.values()) == 100


def test_four_offers_25_each():
    assert set(rebalance([Item(k, 0, False, True) for k in range(4)]).values()) == {25}


def test_pinned_kept_rest_redistributed():
    r = rebalance([Item(1, 25, True, True), Item(2, 0, False, True), Item(3, 0, False, True)])
    assert r == {1: 25, 2: 38, 3: 37}


def test_removed_get_zero():
    r = rebalance([Item(1, 50, False, True), Item(2, 50, False, False)])
    assert r == {1: 100, 2: 0}


def test_pinned_over_100_rejected():
    with pytest.raises(WeightError):
        rebalance([Item(1, 70, True, True), Item(2, 40, True, True), Item(3, 0, False, True)])


def test_all_pinned_must_sum_100():
    with pytest.raises(WeightError):
        rebalance([Item(1, 30, True, True), Item(2, 30, True, True)])
