import numpy as np
import pandas as pd

from src.distance_calculator import haversine, haversine_matrix
from src.distance_matrix import nearest_depots


def test_known_distance_hamburg_berlin():
    # city centres are about 255 km apart in a straight line
    assert abs(haversine(53.551, 9.994, 52.520, 13.405) - 255.3) < 2


def test_identical_points_are_zero():
    assert haversine(48.1, 11.5, 48.1, 11.5) == 0.0


def test_symmetric():
    a = haversine(40.4, -3.7, 51.5, -0.1)
    b = haversine(51.5, -0.1, 40.4, -3.7)
    assert abs(a - b) < 1e-9


def test_matrix_matches_single_calls():
    lat_a, lon_a = np.array([53.5, 48.1]), np.array([10.0, 11.6])
    lat_b, lon_b = np.array([50.1, 52.5, 41.4]), np.array([8.7, 13.4, 2.2])
    m = haversine_matrix(lat_a, lon_a, lat_b, lon_b)
    assert m.shape == (2, 3)
    for i in range(2):
        for j in range(3):
            assert abs(m[i, j] - haversine(lat_a[i], lon_a[i], lat_b[j], lon_b[j])) < 1e-9


def test_invalid_and_missing_coordinates_give_nan():
    m = haversine_matrix(np.array([95.0, np.nan, 50.0]), np.array([10.0, 10.0, 10.0]),
                         np.array([50.0, 50.0]), np.array([10.0, 250.0]))
    assert np.isnan(m[0]).all()      # latitude above 90
    assert np.isnan(m[1]).all()      # missing latitude
    assert np.isnan(m[:, 1]).all()   # depot longitude above 180
    assert m[2, 0] == 0.0


def test_nearest_depots_ranked():
    m = np.array([[30.0, 10.0, 20.0], [5.0, np.nan, 1.0]])
    depots = pd.DataFrame({"depot_id": ["A", "B", "C"]})
    n = nearest_depots(m, depots, k=2)
    assert list(n.loc[0, ["depot_1", "depot_2"]]) == ["B", "C"]
    assert list(n.loc[1, ["depot_1", "depot_2"]]) == ["C", "A"]
