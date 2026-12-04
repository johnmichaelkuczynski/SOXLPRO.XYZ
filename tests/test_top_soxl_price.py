from datetime import datetime, timezone
from inspect import unwrap
from unittest.mock import patch

import pytest
import top_soxl_price
from tiingo_market_data import TiingoError

from top_soxl_price import price_display, quote_day_change
from price_labels import public_price_text


def test_newest_quote_wins():
    now = datetime.now(timezone.utc).isoformat()
    price, context = price_display({"quote": {"price": 55.25, "observed_at": now, "source": "Tiingo"}})
    assert price == 55.25
    assert "Schwab" not in context
    assert "Yahoo" not in context


def test_daily_close_never_used_as_fallback():
    assert price_display({"history": {"prices": [51.2], "dates": ["2026-11-13"]}})[0] is None


def test_missing_and_invalid_quotes():
    assert price_display(None)[0] is None
    assert price_display({"quote": {"price": float("nan"), "observed_at": "invalid"}})[0] is None


def test_other_provider_quote_is_not_displayed():
    assert price_display({
        "quote": {"price": 40, "observed_at": "2026-01-01T16:00:00+00:00"},
        "history": {"prices": [51.2], "dates": ["2026-11-13"]},
    })[0] is None


def test_public_errors_do_not_show_provider_names_or_raw_setup_path():
    text = public_price_text(
        "Schwab price unavailable. Authorize at /auth/schwab/connect. Yahoo Finance update failed."
    )
    assert "schwab" not in text.lower()
    assert "yahoo" not in text.lower()
    assert "unavailable" in text
    assert "connection page" in text


@pytest.mark.parametrize("failure", [
    None,
    TiingoError("The owner must authorize price feed at the price-feed connection page."),
    OSError("Token storage cannot be read."),
])
def test_missing_price_does_not_render_warning_banner_or_setup_commentary(failure):
    with patch("live_market_quote.fetch_live_quote") as fetch, \
         patch.object(top_soxl_price, "st") as st:
        if isinstance(failure, Exception):
            fetch.side_effect = failure
        else:
            fetch.return_value = failure
        unwrap(top_soxl_price.render_top_soxl_price)()
        st.error.assert_not_called()
        st.warning.assert_not_called()
        html = st.markdown.call_args.args[0]
        assert "—" in html
        assert "Current price unavailable" not in html
        assert "authorize" not in html
        assert "Token storage" not in html


def test_valid_price_and_timestamp_still_render():
    now = datetime.now(timezone.utc).isoformat()
    with patch("live_market_quote.fetch_live_quote", return_value={
        "source": "Tiingo", "price": 55.25, "observed_at": now,
        "observed_label": "12:00 PM ET", "session": "Regular session",
    }), patch.object(top_soxl_price, "st") as st:
        unwrap(top_soxl_price.render_top_soxl_price)()
        html = st.markdown.call_args.args[0]
        assert "$55.25" in html
        assert "12:00 PM ET" in html
        st.error.assert_not_called()


def test_price_and_negative_day_change_use_one_request_in_that_order():
    now = datetime.now(timezone.utc).isoformat()
    quote = {
        "source": "Tiingo", "price": 37.87, "prev_close": 47.62,
        "observed_at": now, "observed_label": "10:19 AM ET", "session": "Regular session",
    }
    with patch("live_market_quote.fetch_live_quote", return_value=quote) as fetch, \
         patch.object(top_soxl_price, "st") as st:
        unwrap(top_soxl_price.render_top_soxl_price)()
        fetch.assert_called_once_with()
        rendered = [call.args[0] for call in st.markdown.call_args_list]
        assert "$37.87" in rendered[0]
        assert rendered[1] == "### Day change: -20.47% ($-9.75)"


@pytest.mark.parametrize("previous", [None, 0, -10, float("nan"), float("inf"), True, "bad"])
def test_invalid_previous_close_cannot_create_a_day_change(previous):
    quote = {
        "source": "Tiingo", "price": 37.87, "prev_close": previous,
        "observed_at": datetime.now(timezone.utc).isoformat(),
    }
    assert quote_day_change(quote) is None


def test_missing_quote_cannot_create_a_day_change():
    assert quote_day_change(None) is None


def test_old_quote_change_is_explicitly_dated_not_called_today():
    now = datetime(2026, 12, 4, 15, tzinfo=timezone.utc)
    change = quote_day_change({
        "source": "Tiingo", "price": 47.62, "prev_close": 42.1,
        "observed_at": "2026-12-03T21:00:00+00:00",
    }, now=now)
    assert change["label"] == "Day change (Dec 03, 2026)"
