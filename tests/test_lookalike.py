from wlq.lookalike import _auc, _capture, score


def test_auc_perfect_and_random():
    assert _auc([3, 2, 1, 0], [True, True, False, False]) == 1.0
    assert _auc([1, 1, 1, 1], [True, False, True, False]) == 0.5


def test_capture_lift():
    c = _capture([9, 8, 1, 1, 1, 1, 1, 1, 1, 1], [True, False, True] + [False] * 7, 0.10)
    assert (c["hits"], c["of"], c["parcels"]) == (1, 2, 1)
    assert round(c["lift"], 1) == 5.0


def test_score_rebuild_profile():
    cottage = {"use_code": "101", "land_val": 900_000, "bldg_val": 150_000, "total_val": 1_050_000,
               "year_built": 1948, "res_area": 932, "ls_date": "20200615", "fy": 2022}
    s, why = score(cottage)
    assert s == 10 + 20 + 15 + 10 + 10 + 10 and len(why) == 6
    new_house = {**cottage, "land_val": 300_000, "bldg_val": 900_000, "total_val": 1_200_000, "year_built": 2015,
                 "res_area": 3500, "ls_date": "20050101"}
    assert score(new_house)[0] == 10
