"""
Option Pulse Pro engine — the same maths as option_pulse_pro.pine, in Python.

Feed it 1-minute candles (any source: Dhan API, Kite Connect, a CSV export) and it returns every line:
  institutional   monthly anchored VWAP of hlc3 (green line)           — exact copy
  seller_zone     session VWAP of hlc3 + k·σ, k = 3 (red line)          — exact copy
  buyer_zone      session VWAP of hlc3 − k·σ, floored at 0 (dark green) — exact copy
  session_vwap    session VWAP of hlc3
  main_trend      volume-weighted centre (elastic VWMA 62 of hlc3) ± 2·ATR(14), lower band while bullish,
                  upper band while bearish, flips when close crosses it (blue/pink line) — fitted, ~1–2 pt error
  main_dir        -1 bullish (blue), +1 bearish (pink)
  running         EMA 9 of close (edge of the pullback wedge) — by eye
plus pair_state() for the CE/PE table and itm_pair() for the daily strike rule.

Input DataFrame columns: time (tz-aware or ISO string with +05:30), open, high, low, close, volume.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

IST = "Asia/Kolkata"


def _prep(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d.columns = [c.lower() for c in d.columns]
    d["time"] = pd.to_datetime(d["time"], utc=True).dt.tz_convert(IST)
    d = d.sort_values("time").reset_index(drop=True)
    d["volume"] = d["volume"].fillna(0.0).astype(float)
    d["hlc3"] = (d["high"] + d["low"] + d["close"]) / 3.0
    d["date"] = d["time"].dt.date
    d["month"] = d["time"].dt.year * 100 + d["time"].dt.month
    return d


def _anchored_vwap(d: pd.DataFrame, group_key: pd.Series, mult: float):
    """VWAP of hlc3 and its ±mult·σ bands, cumulative inside each group (session or month)."""
    pv = (d["hlc3"] * d["volume"]).groupby(group_key).cumsum()
    vv = d["volume"].groupby(group_key).cumsum()
    pv2 = (d["hlc3"] ** 2 * d["volume"]).groupby(group_key).cumsum()
    vwap = np.where(vv > 0, pv / vv.replace(0, np.nan), d["hlc3"])
    var = np.where(vv > 0, pv2 / vv.replace(0, np.nan) - vwap ** 2, 0.0)
    sd = np.sqrt(np.clip(np.nan_to_num(var), 0, None))
    return pd.Series(vwap, index=d.index), pd.Series(vwap + mult * sd, index=d.index), pd.Series(vwap - mult * sd, index=d.index)


def _rma(x: pd.Series, n: int) -> pd.Series:
    """TradingView's ta.rma: first value is the SMA of the first n values, then recursive with alpha = 1/n."""
    out = np.full(len(x), np.nan)
    vals = x.to_numpy(dtype=float)
    if len(vals) < n:
        return pd.Series(out, index=x.index)
    s = np.nanmean(vals[:n])
    out[n - 1] = s
    a = 1.0 / n
    for i in range(n, len(vals)):
        s = s + a * (vals[i] - s)
        out[i] = s
    return pd.Series(out, index=x.index)


def _evwma(src: pd.Series, vol: pd.Series, n: int) -> pd.Series:
    """Elastic volume-weighted moving average (as used in the Pine script): s = s·(V−v)/V + v·src/V, V = sum(vol, n)."""
    s_vals = src.to_numpy(dtype=float)
    v_vals = vol.to_numpy(dtype=float)
    out = np.empty(len(s_vals))
    run = 0.0
    s = np.nan
    for i in range(len(s_vals)):
        run += v_vals[i]
        if i >= n:
            run -= v_vals[i - n]
        if np.isnan(s):
            s = s_vals[i]
        elif run > 0:
            s = s * (run - v_vals[i]) / run + v_vals[i] * s_vals[i] / run
        out[i] = s
    return pd.Series(out, index=src.index)


def compute_lines(df: pd.DataFrame, *, zone_mult: float = 3.0, mt_len: int = 62, mt_atr: int = 14,
                  mt_factor: float = 2.0, run_len: int = 9) -> pd.DataFrame:
    d = _prep(df)
    # Institutional Breakout Zone: VWAP anchored to the month (and to the first bar)
    d["institutional"], _, _ = _anchored_vwap(d, d["month"], 0.0)
    # Seller / Buyer zones: session VWAP ± k·σ
    d["session_vwap"], d["seller_zone"], lower = _anchored_vwap(d, d["date"], zone_mult)
    d["buyer_zone"] = lower.clip(lower=0.0)
    # Main Trend: EVWMA centre ± factor × ATR, with flip logic
    centre = _evwma(d["hlc3"], d["volume"], mt_len)
    prev_close = d["close"].shift(1).fillna(d["close"])
    tr = pd.concat([d["high"] - d["low"], (d["high"] - prev_close).abs(), (d["low"] - prev_close).abs()], axis=1).max(axis=1)
    atr = _rma(tr, mt_atr).fillna(tr.expanding().mean())
    upper = centre + mt_factor * atr
    lowerb = centre - mt_factor * atr
    close = d["close"].to_numpy()
    up = upper.to_numpy(); lo = lowerb.to_numpy()
    direction = np.ones(len(d), dtype=int)
    line = np.empty(len(d))
    dcur = 1
    for i in range(len(d)):
        if dcur == 1 and close[i] > up[i]:
            dcur = -1
        elif dcur == -1 and close[i] < lo[i]:
            dcur = 1
        direction[i] = dcur
        line[i] = lo[i] if dcur == -1 else up[i]
    d["mt_centre"] = centre
    d["mt_upper"] = upper
    d["mt_lower"] = lowerb
    d["main_dir"] = direction
    d["main_trend"] = line
    # Running line
    d["running"] = d["close"].ewm(span=run_len, adjust=False).mean()
    # positions
    d["pos_vwap"] = np.sign(d["close"] - d["institutional"]).astype(int)
    d["above_seller_zone"] = d["close"] > d["seller_zone"]
    d["below_buyer_zone"] = d["close"] < d["buyer_zone"]
    return d


def itm_pair(index_open: float, step: int = 100) -> tuple[int, int]:
    """The paid method's daily strikes: call rounded down to the step, put rounded up (next step if exactly on one)."""
    ce = int(np.floor(index_open / step) * step)
    pe = int(np.ceil(index_open / step) * step)
    if pe == ce:
        pe += step
    return ce, pe


def oi_class(price: pd.Series, oi: pd.Series, lookback: int = 5) -> pd.Series:
    dp = price - price.shift(lookback)
    doi = oi - oi.shift(lookback)
    out = pd.Series("n/a", index=price.index, dtype=object)
    out[(dp > 0) & (doi > 0)] = "Long buildup"
    out[(dp > 0) & (doi < 0)] = "Short covering"
    out[(dp < 0) & (doi > 0)] = "Short buildup"
    out[(dp < 0) & (doi < 0)] = "Long unwinding"
    out[(dp == 0) | (doi == 0)] = "Flat"
    return out


def pair_state(ce: pd.DataFrame, pe: pd.DataFrame, fut: pd.DataFrame | None = None, *, use_oi: bool = True) -> pd.DataFrame:
    """Combine a CE and a PE (both from compute_lines) on common timestamps into the table's STATE column."""
    c = ce.set_index("time")[["close", "institutional", "pos_vwap", "main_dir", "main_trend"]].add_prefix("ce_")
    p = pe.set_index("time")[["close", "institutional", "pos_vwap", "main_dir", "main_trend"]].add_prefix("pe_")
    j = c.join(p, how="inner")
    if fut is not None and "oi" in [x.lower() for x in fut.columns]:
        f = fut.copy(); f.columns = [x.lower() for x in f.columns]
        f["time"] = pd.to_datetime(f["time"], utc=True).dt.tz_convert(IST)
        f = f.set_index("time")
        j["fut_oi_class"] = oi_class(f["close"], f["oi"]).reindex(j.index).ffill()
    else:
        j["fut_oi_class"] = "n/a"
    bull_oi = (~use_oi) | j["fut_oi_class"].isin(["Long buildup", "Short covering", "n/a", "Flat"])
    bear_oi = (~use_oi) | j["fut_oi_class"].isin(["Short buildup", "Long unwinding", "n/a", "Flat"])
    state = pd.Series("NEUTRAL", index=j.index, dtype=object)
    long_zone = (j["ce_pos_vwap"] == 1) & (j["pe_pos_vwap"] == -1)
    short_zone = (j["pe_pos_vwap"] == 1) & (j["ce_pos_vwap"] == -1)
    decay = (j["ce_pos_vwap"] == -1) & (j["pe_pos_vwap"] == -1)
    state[long_zone] = "LONG (no OI confirm)"
    state[long_zone & bull_oi] = "LONG SETUP"
    state[short_zone] = "SHORT (no OI confirm)"
    state[short_zone & bear_oi] = "SHORT SETUP"
    state[decay] = "PREMIUM DECAY"
    j["state"] = state
    return j.reset_index()


def load_tradingview_export(path: str) -> pd.DataFrame:
    """Read a TradingView 'Export chart data' CSV (needs the Volume indicator on the chart)."""
    raw = pd.read_csv(path)
    cols = {c: c.lower() for c in raw.columns}
    raw = raw.rename(columns=cols)
    vol_col = next((c for c in raw.columns if c.startswith("volume")), None)
    out = raw[["time", "open", "high", "low", "close"]].copy()
    out["volume"] = raw[vol_col] if vol_col else 0.0
    return out
