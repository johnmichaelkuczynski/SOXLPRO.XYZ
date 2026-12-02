"""Full-history SOXL mean-trend summary, independent of chart navigation."""
import numpy as np
import pandas as pd
import streamlit as st

from landing_signal import completed_close_history


def compute_mean_summary(price_data, quote=None, now=None):
    closes = completed_close_history(price_data, now=now)
    closes = closes[np.isfinite(closes)]
    if len(closes) < 2:
        return None
    days = np.asarray((closes.index - closes.index[0]).total_seconds(), dtype=float) / 86400
    if days[-1] <= 0:
        return None
    logs = np.log(closes.to_numpy(dtype=float))
    centered = days - days.mean()
    slope = float(np.dot(centered, logs - logs.mean()) / np.dot(centered, centered))
    intercept = float(logs.mean() - slope * days.mean())
    quote = quote or {}
    try:
        price = float(quote.get("price"))
    except (TypeError, ValueError):
        price = np.nan
    live = np.isfinite(price) and price > 0
    position_date = closes.index[-1]
    if live:
        observed = pd.to_datetime(quote.get("observed_at"), utc=True, errors="coerce")
        if pd.notna(observed):
            position_date = observed.tz_convert("America/New_York").tz_localize(None).normalize()
        else:
            live = False
    if not live:
        price = float(closes.iloc[-1])
        position_date = closes.index[-1]
    elapsed = (position_date - closes.index[0]).total_seconds() / 86400
    with np.errstate(over="ignore", invalid="ignore"):
        mean_price = float(np.exp(intercept + slope * elapsed))
        annualized = float(np.expm1(slope * 365.25) * 100)
    if not np.isfinite(mean_price) or mean_price <= 0 or not np.isfinite(annualized):
        return None
    previous = quote.get("prev_close") if live else None
    try:
        previous = float(previous)
    except (TypeError, ValueError):
        previous = np.nan
    # Without a provider's prior close, compare only completed daily closes.
    if not live and len(closes) > 1:
        previous = float(closes.iloc[-2])
    day_dollars = price - previous if np.isfinite(previous) and previous > 0 else None
    return {
        "price": price, "live": live, "date": position_date,
        "mean_price": mean_price, "distance_pct": (price / mean_price - 1) * 100,
        "annualized_pct": annualized,
        "trend": "UP" if slope > 1e-12 else "DOWN" if slope < -1e-12 else "FLAT",
        "day_dollars": day_dollars,
        "day_pct": day_dollars / previous * 100 if day_dollars is not None else None,
        "start": closes.index[0], "end": closes.index[-1], "sessions": len(closes),
        "arithmetic_mean": float(closes.mean()),
    }


@st.fragment(run_every="30s")
def render_mean_summary(price_data, quote=None):
    from live_market_quote import fetch_live_quote
    from tiingo_market_data import TiingoError
    try:
        quote = fetch_live_quote()
    except (TiingoError, OSError):
        quote = None
    summary = compute_mean_summary(price_data, quote)
    if summary is None:
        return
    distance = summary["distance_pct"]
    direction = "BELOW" if distance < -0.05 else "ABOVE" if distance > 0.05 else "AT"
    position = (
        f'{abs(distance):.1f}% {direction} its historical mean trend'
        if direction != "AT" else "At its historical mean trend"
    )
    st.markdown(f"### {position}")
    columns = st.columns(3)
    columns[0].metric("Mean trend", summary["trend"])
    columns[1].metric("Annualized trend", f'{summary["annualized_pct"]:+.2f}% per year')
    columns[2].metric("Mean-trend price", f'${summary["mean_price"]:,.2f}')
    if summary["day_pct"] is not None:
        st.markdown(
            f'**Day change: {summary["day_pct"]:+.2f}% '
            f'(${summary["day_dollars"]:+.2f})**'
        )
    st.write("Direxion Daily Semiconductor Bull 3X Shares")
    with st.expander("Historical mean calculation"):
        basis = "Latest quote" if summary["live"] else "Completed daily close"
        st.write(f'{basis}: ${summary["price"]:,.2f} · Position date: {summary["date"]:%Y-%m-%d}')
        st.write(
            f'All {summary["sessions"]:,} available completed daily closes, '
            f'{summary["start"]:%Y-%m-%d} through {summary["end"]:%Y-%m-%d}.'
        )
        st.write(
            "The mean trend is a least-squares fit of log price against calendar time. "
            "Distance is (price ÷ mean-trend price − 1) × 100. "
            "Annualized trend compounds the fitted daily log slope over 365.25 days. "
            "This full-history calculation stays fixed when you pan or zoom the chart."
        )
        st.write(
            f'Simple historical average: ${summary["arithmetic_mean"]:,.2f}. '
            "This is separate from the time-adjusted mean trend and the chart's "
            "median-anchored channel line."
        )
