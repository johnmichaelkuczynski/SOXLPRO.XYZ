from datetime import datetime
from inspect import unwrap
from unittest.mock import patch
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

import historical_mean_summary
from historical_mean_summary import compute_mean_summary


NOW = datetime(2026, 12, 2, 18, tzinfo=ZoneInfo("America/New_York"))


def history(prices):
    return pd.DataFrame({"Close": prices}, index=pd.date_range("2025-01-01", periods=len(prices)))


def test_known_exponential_mean_and_annualization():
    data = history(10 * np.exp(np.arange(100) * .001))
    result = compute_mean_summary(data, now=NOW)
    assert result["mean_price"] == pytest.approx(data.Close.iloc[-1])
    assert result["distance_pct"] == pytest.approx(0, abs=1e-10)
    assert result["annualized_pct"] == pytest.approx(np.expm1(.001 * 365.25) * 100)
    assert result["trend"] == "UP"


@pytest.mark.parametrize("price, distance", [(5, -50), (15, 50)])
def test_live_price_above_and_below_constant_mean(price, distance):
    result = compute_mean_summary(history([10] * 10), {
        "price": price, "prev_close": 10, "observed_at": "2025-01-11T17:00:00Z",
    }, now=NOW)
    assert result["distance_pct"] == pytest.approx(distance)
    assert result["day_pct"] == pytest.approx(distance)
    assert result["trend"] == "FLAT"


def test_invalid_history_and_quote_use_explicit_close_basis():
    result = compute_mean_summary(history([10, np.inf, 0, np.nan, 10]), {
        "price": 100, "observed_at": "invalid",
    }, now=NOW)
    assert result["sessions"] == 2
    assert result["live"] is False
    assert result["price"] == 10
    assert result["day_pct"] is None
    assert result["day_dollars"] is None
    assert result["distance_pct"] == pytest.approx(0)
    assert compute_mean_summary(history([10]), now=NOW) is None


def test_falling_trend_and_no_invented_live_day_change():
    result = compute_mean_summary(history(100 * np.exp(-np.arange(30) * .002)), {
        "price": 50, "observed_at": "2025-02-01T17:00:00Z",
    }, now=NOW)
    assert result["trend"] == "DOWN"
    assert result["annualized_pct"] < 0
    assert result["day_pct"] is None


def test_render_uses_refreshed_quote_and_keeps_details_collapsed():
    quote = {
        "price": 5, "prev_close": 10, "observed_at": "2025-01-11T17:00:00Z",
        "source": "Tiingo",
    }
    with patch("live_market_quote.fetch_live_quote", return_value=quote), \
         patch.object(historical_mean_summary, "st") as st:
        st.columns.return_value = [st, st, st]
        unwrap(historical_mean_summary.render_mean_summary)(history([10] * 10))
        headings = [call.args[0] for call in st.markdown.call_args_list]
        assert headings == ["### 50.0% BELOW its historical mean trend"]
        st.expander.assert_called_once_with("Historical mean calculation")
        st.warning.assert_not_called()
        st.error.assert_not_called()


def test_missing_quote_never_reports_old_positive_history_as_day_change():
    result = compute_mean_summary(history([42.10, 47.62]), None, now=NOW)
    assert result["live"] is False
    assert result["day_pct"] is None
    assert result["day_dollars"] is None
