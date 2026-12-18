import time, tracemalloc, os, json, sys
import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import mplfinance as mpf
out = sys.argv[1]
def ohlc(n):
    s = 7; rows = []; px = 100.0
    for i in range(n):
        s = (1103515245*s+12345) % 2**31; r = ((s % 2001)-1000)/50000
        o = px; c = px*(1+r); h = max(o,c)*1.002; l = min(o,c)*0.998; v = 1000+(s%500)
        rows.append((o,h,l,c,v)); px = c
    return pd.DataFrame(rows, columns=["Open","High","Low","Close","Volume"], index=pd.date_range("2020-01-01", periods=n, freq="B"))
res = {}
for n in (250, 2500, 10000):
    df = ohlc(n); tracemalloc.start(); t0 = time.perf_counter()
    # markers only at supplied ledger timestamps/prices (never invented)
    entries = pd.Series(np.nan, index=df.index); entries.iloc[n//4] = df["Close"].iloc[n//4]
    exits = pd.Series(np.nan, index=df.index); exits.iloc[n//2] = df["Close"].iloc[n//2]
    ap = [mpf.make_addplot(entries, type="scatter", marker="^", markersize=80),
          mpf.make_addplot(exits, type="scatter", marker="v", markersize=80)]
    f = os.path.join(out, f"report_{n}.png")
    mpf.plot(df, type="candle", volume=True, mav=(20,50), addplot=ap, savefig=dict(fname=f, dpi=100), figsize=(12,7), warn_too_much_data=10**9)
    dt = time.perf_counter()-t0; _, pk = tracemalloc.get_traced_memory(); tracemalloc.stop()
    res[n] = {"seconds": round(dt,2), "py_peak_mib": round(pk/2**20,1), "png_kib": round(os.path.getsize(f)/1024,1)}
print(json.dumps(res, indent=1))
