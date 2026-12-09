"""
Run the engine on a CE and a PE (TradingView exports or any 1-minute CSV with time,open,high,low,close,volume)
and print the last rows of the Option Pulse table.

    python3 run_pair.py CE.csv PE.csv [FUTURES.csv with an 'oi' column]
"""
import sys, os
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from opp_engine import compute_lines, pair_state, load_tradingview_export, itm_pair

def main():
    if len(sys.argv) < 3:
        print(__doc__); return
    ce = compute_lines(load_tradingview_export(sys.argv[1]))
    pe = compute_lines(load_tradingview_export(sys.argv[2]))
    fut = pd.read_csv(sys.argv[3]) if len(sys.argv) > 3 else None
    j = pair_state(ce, pe, fut)
    cols = ["time", "ce_close", "ce_institutional", "ce_main_dir", "pe_close", "pe_institutional", "pe_main_dir", "fut_oi_class", "state"]
    pd.set_option("display.width", 200)
    print(j[cols].tail(15).to_string(index=False))
    last = ce.iloc[-1]
    print(f"\nCE last bar: premium {last.close:.2f} | VWAP {last.institutional:.2f} | Main Trend {'bullish' if last.main_dir == -1 else 'bearish'} {last.main_trend:.2f} | Seller Zone {last.seller_zone:.2f} | Buyer Zone {last.buyer_zone:.2f}")
    print("Example ITM pair for an index open of 25338:", itm_pair(25338))

if __name__ == "__main__":
    main()
