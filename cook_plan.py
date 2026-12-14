"""Coop Chicken hourly cook plan.

Reads the Toast hourly export and prints a cook sheet: how many pieces of
chicken to drop each hour, per location, for a given day.

    python cook_plan.py                      # plan for the day after the last date in the export
    python cook_plan.py --date 2026-10-20    # plan for a specific day
    python cook_plan.py --backtest           # how the plan would have done on the last 2 weeks

Writes cook_sheet.html (printable, one page per location) next to the script.
"""
import argparse
import math
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent

# --- Settings a manager might tweak -----------------------------------------
WEEKS_OF_HISTORY = 6     # look back this many same-weekdays
COVER_PERCENTILE = 0.75  # cook enough to cover demand on 3 of 4 typical days
COOK_INCREMENT = 6       # fryer basket size: round every drop up to a multiple of this
STOCKOUT_BUMP = 1.15     # when an hour sold out, assume real demand was ~15% higher
LAST_COOK_HOUR = "20:00" # no drops after this; later sales come out of the 20:00 drop
CURRENT_PIECES_PER_HOUR = 24
FRYER_MAX = 24           # most pieces the fryer holds in one drop
LOW_CASE = 12            # case down to this many: start a full basket now, don't wait to run out
COOK_MINUTES = 12        # every drop takes 12 minutes, any size


def load_sales(path):
    s = pd.read_csv(path, parse_dates=["date"])
    s = s.sort_values(["location", "date", "hour"]).reset_index(drop=True)
    return s


def estimate_demand(s, cooked_per_hour=CURRENT_PIECES_PER_HOUR):
    """Sales are capped by what was in the case. Flag hours where they ran out
    under the old fixed schedule and bump those up, since true demand was higher."""
    s = s.copy()
    cook = (s.hour <= LAST_COOK_HOUR) * cooked_per_hour
    s["on_hand_end"] = cook.groupby([s.location, s.date]).cumsum() - \
        s.groupby(["location", "date"]).fried_chicken_pieces_sold.cumsum()
    s["sold_out"] = s.on_hand_end <= 0
    s["demand"] = s.fried_chicken_pieces_sold.where(
        ~s.sold_out, s.fried_chicken_pieces_sold * STOCKOUT_BUMP)
    return s


def plan_for_day(s, location, day):
    """Return a DataFrame of hour -> pieces to cook for one location/day."""
    day = pd.Timestamp(day)
    hist = s[(s.location == location) & (s.date < day) &
             (s.date.dt.day_of_week == day.day_of_week)]
    recent_dates = sorted(hist.date.unique())[-WEEKS_OF_HISTORY:]
    hist = hist[hist.date.isin(recent_dates)]
    if hist.empty:
        raise SystemExit(f"No history for {location} on {day.day_name()}s.")

    target = hist.groupby("hour").demand.quantile(COVER_PERCENTILE)
    hours = sorted(target.index)
    cook_hours = [h for h in hours if h <= LAST_COOK_HOUR]

    # Cook so the case covers the expected demand through the end of each hour.
    # Anything after the last cook hour is covered by that last drop.
    rows, cum_cooked, cum_target = [], 0, 0.0
    for h in cook_hours:
        cum_target += target[h]
        if h == LAST_COOK_HOUR:
            cum_target += sum(target[x] for x in hours if x > LAST_COOK_HOUR)
        need = max(0.0, cum_target - cum_cooked)
        pieces = int(math.ceil(need / COOK_INCREMENT) * COOK_INCREMENT) if need > 0 else 0
        cum_cooked += pieces
        rows.append({"hour": h, "cook": pieces, "expected_sales": round(target[h])})
    return pd.DataFrame(rows)


def drops(plan):
    """Turn the hourly plan into fryer drops. Each drop starts COOK_MINUTES before
    it's needed; an hour that needs more than the fryer holds gets a second drop
    ready at half past."""
    out = []
    for r in plan.itertuples():
        if not r.cook:
            continue
        ready = pd.Timestamp(f"2000-01-01 {r.hour}")
        n = math.ceil(r.cook / FRYER_MAX)
        first = int(math.ceil(r.cook / n / COOK_INCREMENT) * COOK_INCREMENT)
        sizes = [first] + [(r.cook - first) // (n - 1)] * (n - 1) if n > 1 else [r.cook]
        for i, size in enumerate(sizes):
            t = ready + pd.Timedelta(minutes=60 * i / n)
            out.append({"start": t - pd.Timedelta(minutes=COOK_MINUTES), "ready": t, "pieces": size})
    return pd.DataFrame(out)


def backtest(s, weeks=2):
    """Replay the last `weeks` of data: plan each day using only prior data,
    then compare against what actually sold. Actual sales were capped by the old
    schedule, so 'sold out' here is conservative."""
    last = s.date.max()
    days = pd.date_range(last - pd.Timedelta(days=7 * weeks - 1), last)
    out = []
    for loc in s.location.unique():
        for d in days:
            plan = plan_for_day(s, loc, d).set_index("hour").cook
            actual = s[(s.location == loc) & (s.date == d)].set_index("hour")
            on_hand, short_hours = 0, 0
            for h, row in actual.iterrows():
                on_hand += plan.get(h, 0)
                if row.demand > on_hand:
                    short_hours += 1
                on_hand = max(0, on_hand - row.demand)
            cooked = plan.sum()
            out.append({"location": loc, "date": d.date(), "new_cooked": cooked,
                        "new_waste": on_hand, "new_short_hours": short_hours,
                        "old_cooked": 240,
                        "old_waste": 240 - actual.fried_chicken_pieces_sold.sum(),
                        "old_short_hours": int(actual.sold_out.sum())})
    return pd.DataFrame(out)


def render_html(plans, day):
    day = pd.Timestamp(day)
    pages = []
    for loc, plan in plans.items():
        rows = "".join(
            f"<tr><td>{d.start:%-I:%M}</td><td class='cook'>{d.pieces}</td><td>{d.ready:%-I:%M}</td></tr>"
            for d in drops(plan).itertuples())
        pages.append(f"""
<section>
  <h1>{loc}</h1>
  <h2>{day.strftime('%A, %B %-d')} &middot; Chicken drops</h2>
  <table>
    <tr><th>Start frying</th><th>Pieces</th><th>Ready</th></tr>
    {rows}
    <tr class='total'><td>Total</td><td class='cook'>{plan.cook.sum()}</td><td></td></tr>
  </table>
  <ul>
    <li>Start each drop at the time shown. It's ready {COOK_MINUTES} minutes later.</li>
    <li><b>Case down to {LOW_CASE} or fewer and the next drop is 10+ minutes away? Start a full {FRYER_MAX} now</b> (same {COOK_MINUTES} minutes as a small drop) and write the time below.</li>
    <li>Still have more than {COOK_INCREMENT * 2} pieces in the case at a drop time? Cook {COOK_INCREMENT} less.</li>
  </ul>
  <p style="font-size:20px">Ran low at: ________ &nbsp; ________ &nbsp; ________</p>
  <p style="font-size:20px">Pieces left at close: ________</p>
</section>""")
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Cook sheet {day.date()}</title>
<style>
body{{font-family:-apple-system,Helvetica,Arial,sans-serif;margin:24px}}
section{{page-break-after:always;max-width:520px;margin-bottom:48px}}
h1{{margin:0;font-size:36px}} h2{{margin:4px 0 16px;font-weight:normal;font-size:20px}}
table{{border-collapse:collapse;width:100%;font-size:28px}}
td,th{{border:2px solid #000;padding:8px 14px;text-align:left}}
th{{font-size:18px;background:#eee}} td.cook{{font-weight:bold;text-align:center;font-size:36px}}
tr.total td{{background:#eee;font-size:22px}} ul{{font-size:16px;line-height:1.5}}
</style></head><body>{''.join(pages)}</body></html>"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sales", default=HERE / "data" / "toast_hourly_sales.csv")
    ap.add_argument("--date", help="day to plan (YYYY-MM-DD); default = day after last data")
    ap.add_argument("--out", default=HERE / "cook_sheet.html")
    ap.add_argument("--backtest", action="store_true")
    args = ap.parse_args()

    s = estimate_demand(load_sales(args.sales))

    if args.backtest:
        bt = backtest(s)
        summary = bt.groupby("location")[["old_cooked", "new_cooked", "old_waste", "new_waste",
                                          "old_short_hours", "new_short_hours"]].sum()
        print(bt.to_string(index=False))
        print("\nTotals over backtest window:")
        print(summary.to_string())
        return

    day = pd.Timestamp(args.date) if args.date else s.date.max() + pd.Timedelta(days=1)
    plans = {loc: plan_for_day(s, loc, day) for loc in sorted(s.location.unique())}
    for loc, plan in plans.items():
        print(f"\n{loc} — {day.strftime('%a %b %-d')}")
        for d in drops(plan).itertuples():
            print(f"  start {d.start:%-I:%M}  {d.pieces:>3} pcs  (ready {d.ready:%-I:%M})")
        print(f"  total {plan.cook.sum()}")
    Path(args.out).write_text(render_html(plans, day))
    print(f"\nPrintable sheet: {args.out}")


if __name__ == "__main__":
    main()
