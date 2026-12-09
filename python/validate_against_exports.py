"""Check the Python engine against the paid indicator's exported values (TradingView CSV exports)."""
import sys, glob, os
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from opp_engine import compute_lines, load_tradingview_export

def report(path):
    raw = pd.read_csv(path); raw.columns = [c.lower() for c in raw.columns]
    df = load_tradingview_export(path)
    out = compute_lines(df)
    t = pd.to_datetime(raw["time"], utc=True).dt.tz_convert("Asia/Kolkata")
    full_days = t.dt.date[t.dt.strftime("%H:%M") == "09:15"].unique()   # sessions whose first bar is in the file
    mask = t.dt.date.isin(full_days).to_numpy()
    print("==", os.path.basename(path), f"rows={len(raw)} full sessions={len(full_days)}")
    pairs = {"institutional zone": "institutional", "seller zone": "seller_zone", "itm main trend": "main_trend"}
    for paid_col, mine in pairs.items():
        if paid_col in raw.columns:
            paid = raw[paid_col].to_numpy(dtype=float)
            diff = np.abs(paid - out[mine].to_numpy())[mask & ~np.isnan(paid)]
            print(f"   {paid_col:20s} vs {mine:14s}: mean |diff| = {np.nanmean(diff):.4f}   max = {np.nanmax(diff):.3f}")

if __name__ == "__main__":
    paths = sys.argv[1:] or glob.glob("*.csv")
    for p in paths:
        report(p)
