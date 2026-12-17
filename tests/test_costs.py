import numpy as np

from src.cost_calculator import handling_cost, transport_cost, trucks_needed


def test_trucks_needed(config):
    assert trucks_needed(3, "20GP", config) == 2   # 2 per truck
    assert trucks_needed(3, "40HC", config) == 3


def test_transport_cost_formula(config):
    config["cost"].update(cost_per_km=2.0, round_trip=True, min_transport_charge=0)
    cost = transport_cost(np.array([100.0]), 1, "40HC", np.array(["DE"]), config)[0]
    assert cost == 100 * 2 * 2.0 * 1.0


def test_minimum_charge(config):
    config["cost"]["min_transport_charge"] = 150
    cost = transport_cost(np.array([1.0]), 1, "40HC", np.array(["DE"]), config)[0]
    assert cost == 150


def test_regional_factor(config):
    config["cost"].update(min_transport_charge=0)
    de = transport_cost(np.array([100.0]), 1, "40HC", np.array(["DE"]), config)[0]
    ch = transport_cost(np.array([100.0]), 1, "40HC", np.array(["CH"]), config)[0]
    assert abs(ch / de - config["cost"]["regional_factor"]["CH"]) < 1e-9


def test_handling_cost_missing_is_zero():
    assert handling_cost(np.array([np.nan, 40.0]), 2).tolist() == [0.0, 80.0]
