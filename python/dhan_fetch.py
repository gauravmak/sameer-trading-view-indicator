"""
Template: pull 1-minute candles from Dhan's API v2 and feed them to the engine.
Needs DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN in the environment, and the security IDs of the contracts
(from Dhan's instrument master CSV: https://images.dhan.co/api-data/api-scrip-master.csv).
Untested here: no Dhan credentials in this environment. Check field names against https://dhanhq.co/docs/v2/.
"""
import os, sys, datetime as dt
import requests, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from opp_engine import compute_lines, pair_state

BASE = "https://api.dhan.co/v2"

def intraday(security_id: str, exchange_segment: str = "NSE_FNO", days: int = 5) -> pd.DataFrame:
    hdr = {"access-token": os.environ["DHAN_ACCESS_TOKEN"], "client-id": os.environ["DHAN_CLIENT_ID"], "Content-Type": "application/json"}
    to = dt.date.today(); frm = to - dt.timedelta(days=days)
    body = {"securityId": security_id, "exchangeSegment": exchange_segment, "instrument": "OPTIDX", "interval": "1",
            "fromDate": frm.isoformat(), "toDate": to.isoformat()}
    r = requests.post(f"{BASE}/charts/intraday", json=body, headers=hdr, timeout=30)
    r.raise_for_status()
    j = r.json()
    df = pd.DataFrame({"time": pd.to_datetime(j["timestamp"], unit="s", utc=True), "open": j["open"], "high": j["high"],
                       "low": j["low"], "close": j["close"], "volume": j["volume"]})
    return df

if __name__ == "__main__":
    ce_id, pe_id = sys.argv[1], sys.argv[2]       # security IDs of the CE and PE contracts
    ce = compute_lines(intraday(ce_id)); pe = compute_lines(intraday(pe_id))
    j = pair_state(ce, pe)
    print(j[["time", "ce_close", "pe_close", "state"]].tail(10).to_string(index=False))
