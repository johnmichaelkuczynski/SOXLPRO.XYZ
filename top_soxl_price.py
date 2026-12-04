"""Prominent, independently refreshed price using the existing saved market feed."""
from datetime import datetime, timezone
from html import escape
from math import isfinite
from zoneinfo import ZoneInfo

import streamlit as st
from price_labels import public_price_text


def price_display(saved, now=None):
    """Format only the current Tiingo request result; never use stored fallbacks."""
    saved = saved or {}
    now = now or datetime.now(timezone.utc)
    candidates = []
    for quote in (saved.get("quote"),):
        if not isinstance(quote, dict):
            continue
        if quote.get("source") != "Tiingo":
            continue
        try:
            price = float(quote["price"])
            observed = datetime.fromisoformat(quote["observed_at"].replace("Z", "+00:00"))
            if observed.tzinfo is None or not isfinite(price) or price <= 0:
                continue
            if (observed - now).total_seconds() > 60:
                continue
            candidates.append((observed, price, quote))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    if candidates:
        observed, price, quote = max(candidates, key=lambda item: item[0])
        context = " · ".join(str(part) for part in (
            quote.get("session"),
            quote.get("observed_label") or observed.isoformat(),
        ) if part)
        return price, public_price_text(context)
    return None, "Current price unavailable."


def quote_day_change(quote, now=None):
    """Use the very same validated quote and its provider's previous close."""
    now = now or datetime.now(timezone.utc)
    price, _ = price_display({"quote": quote}, now=now)
    if price is None:
        return None
    try:
        raw_previous = quote.get("prev_close")
        if isinstance(raw_previous, bool):
            return None
        previous = float(raw_previous)
        if not isfinite(previous) or previous <= 0:
            return None
        observed = datetime.fromisoformat(quote["observed_at"].replace("Z", "+00:00"))
    except (TypeError, ValueError, KeyError, OverflowError):
        return None
    eastern = ZoneInfo("America/New_York")
    quote_date = observed.astimezone(eastern).date()
    label = (
        "Day change" if quote_date == now.astimezone(eastern).date()
        else f"Day change ({quote_date:%b %d, %Y})"
    )
    dollars = price - previous
    return {"dollars": dollars, "percent": dollars / previous * 100, "label": label}


@st.fragment(run_every="30s")
def render_top_soxl_price():
    from live_market_quote import fetch_live_quote
    from tiingo_market_data import TiingoError
    quote = None
    try:
        quote = fetch_live_quote()
        price, context = price_display({"quote": quote})
    except TiingoError as exc:
        price, context = None, "Current price unavailable. " + public_price_text(exc)
    except OSError:
        price, context = None, "Current price unavailable. Token storage cannot be read."
    display = f"${price:,.2f}" if price is not None else "—"
    context_html = (
        '<div style="font-size:.85rem;color:#475569;margin-top:6px;">'
        f'{escape(context)}</div>'
        if price is not None and context else ""
    )
    st.markdown(
        '<section aria-label="Latest SOXL price" style="margin:0 0 16px;">'
        '<div style="font-size:1rem;font-weight:750;color:#475569;">SOXL</div>'
        f'<div style="font-size:clamp(3.5rem,8vw,6rem);font-weight:800;'
        f'line-height:1.1;color:#0f172a;font-variant-numeric:tabular-nums;">{display}</div>'
        f'{context_html}</section>',
        unsafe_allow_html=True,
    )
    change = quote_day_change(quote)
    if change is not None:
        st.markdown(
            f'### {change["label"]}: {change["percent"]:+.2f}% '
            f'(${change["dollars"]:+.2f})'
        )
