"""预测纯函数：手算夹具 + 合成周季节序列验证 Holt-Winters 优于季节朴素基线。"""
import numpy as np
import pandas as pd
from hypothesis import given, settings
from hypothesis import strategies as st

from app.analytics import forecast


def test_seasonal_naive():
    dates = pd.date_range("2026-01-01", periods=21)
    series = pd.Series(range(21), index=dates, dtype=float)
    pred = forecast.seasonal_naive(series.iloc[:14], 21)
    assert pred.tolist() == list(range(7, 14)) * 3


def test_error_metrics_hand():
    out = forecast.error_metrics([10, 20, 0], [12, 18, 5])
    assert out["mae"] == 3.0           # (2+2+5)/3
    assert out["mape"] == 0.15         # (2/10+2/20)/2，跳过实际为 0 的点


def test_error_metrics_all_zero():
    assert forecast.error_metrics([0, 0], [1, 2])["mape"] is None


def test_prediction_band():
    lower, upper = forecast.prediction_band([10, 1], 2.0)
    assert round(lower[0], 2) == 6.08  # 10-1.96*2
    assert round(upper[0], 2) == 13.92
    assert lower[1] == 0.0             # 1-3.92 截断到 0


def test_is_sufficient():
    dates = pd.date_range("2026-01-01", periods=40)
    assert forecast.is_sufficient(pd.Series(2.0, index=dates))
    assert not forecast.is_sufficient(pd.Series(0.0, index=dates))
    sparse = pd.Series(0.0, index=dates)
    sparse.iloc[:10] = 5.0
    assert not forecast.is_sufficient(sparse)   # 有效天数 10 < 28


def test_holt_winters_beats_naive_on_weekly_season():
    rng = np.random.default_rng(42)
    n = 120
    dates = pd.date_range("2026-01-01", periods=n)
    weekly = 20 * np.sin(2 * np.pi * np.arange(n) / 7)
    values = 100 + weekly + rng.normal(0, 3, n)
    series = pd.Series(values, index=dates)
    train, test = series.iloc[:106], series.iloc[106:]
    hw = forecast.holt_winters(train, 14)
    naive = forecast.seasonal_naive(train, len(test))
    assert len(hw) == 14
    assert (hw >= 0).all()
    hw_mae = forecast.error_metrics(test.to_numpy(), hw)["mae"]
    naive_mae = forecast.error_metrics(test.to_numpy(), naive)["mae"]
    assert hw_mae < naive_mae, f"HW {hw_mae} 应优于朴素 {naive_mae}"


@settings(max_examples=8, deadline=None)
@given(train=st.lists(st.integers(1, 20), min_size=35, max_size=45), horizon=st.integers(7, 28))
def test_model_cache_equals_fresh_fit_and_is_mutation_safe(train, horizon):
    series = pd.Series(train, dtype=float)
    fresh = forecast._fit(series.to_numpy(), horizon)
    first = forecast.holt_winters(series, horizon)
    np.testing.assert_array_equal(first, fresh)
    first[0] = -1
    np.testing.assert_array_equal(forecast.holt_winters(series, horizon), fresh)


@given(week=st.lists(st.integers(0, 200), min_size=7, max_size=7), horizon=st.integers(7, 28))
def test_fixed_origin_repeats_last_training_week(week, horizon):
    train = pd.Series([0] * 28 + week)
    assert forecast.seasonal_naive(train, horizon).tolist() == [week[i % 7] for i in range(horizon)]


@settings(max_examples=40)
@given(sales=st.lists(st.tuples(st.integers(0, 30), st.integers(0, 30)), min_size=1, max_size=40))
def test_zero_demand_changes_mae_but_does_not_enter_mape(sales):
    actual, forecasted = zip(*sales, strict=True)
    result = forecast.error_metrics(actual, forecasted)
    absolute = [abs(y - pred) for y, pred in sales]
    relative = [abs(y - pred) / y for y, pred in sales if y]
    assert result["mae"] == round(sum(absolute) / len(absolute), 3)
    if relative:
        assert abs(result["mape"] - sum(relative) / len(relative)) <= 0.000050001
    else:
        assert result["mape"] is None
    extra = forecast.error_metrics([*actual, 0], [*forecasted, 50])
    assert extra["mape"] == result["mape"] and extra["mae"] > result["mae"]


@settings(max_examples=32)
@given(days=st.integers(0, 42), extra=st.integers(0, 60), zeros=st.integers(0, 20))
def test_training_eligibility_requires_both_volume_and_active_days(days, extra, zeros):
    history = [1] * days + [0] * zeros
    if days:
        history[0] += extra
    eligible = days >= 28 and days + extra >= 50
    assert forecast.is_sufficient(pd.Series(history, dtype=float)) == eligible
