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
HOLD_MINUTES = 90        # Coop's hard line: chicken under the lamp this long gets tossed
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


def split(hour, pieces):
    """One hour's pieces as fryer batches: (ready minute of day, size). No batch is
    over FRYER_MAX; an hour that needs more gets a second batch ready at half past."""
    if not pieces:
        return []
    ready = int(hour[:2]) * 60
    n = math.ceil(pieces / FRYER_MAX)
    first = int(math.ceil(pieces / n / COOK_INCREMENT) * COOK_INCREMENT)
    sizes = [first] + [(pieces - first) // (n - 1)] * (n - 1) if n > 1 else [pieces]
    return [(ready + 60 * i // n, size) for i, size in enumerate(sizes)]


def simulate(batches, demand_by_hour, until=None):
    """Minute-by-minute case: customers spread evenly through each hour, oldest
    chicken sells first, anything held HOLD_MINUTES gets tossed.
    Returns (short pieces by hour, pieces tossed, pieces left at close)."""
    stock, queue = [], sorted(batches)
    short, tossed = {}, 0.0
    hours = sorted(demand_by_hour)
    end = (int(until[:2]) + 1) * 60 if until else (int(hours[-1][:2]) + 1) * 60
    for m in range(int(hours[0][:2]) * 60, end):
        while queue and queue[0][0] <= m:
            stock.append(list(queue.pop(0)))
        tossed += sum(b[1] for b in stock if m - b[0] >= HOLD_MINUTES)
        stock = [b for b in stock if m - b[0] < HOLD_MINUTES and b[1] > 1e-9]
        hour = f"{m // 60:02d}:00"
        want = demand_by_hour.get(hour, 0) / 60
        while want > 1e-9 and stock:
            take = min(want, stock[0][1])
            stock[0][1] -= take
            want -= take
            if stock[0][1] <= 1e-9:
                stock.pop(0)
        short[hour] = short.get(hour, 0) + want
    return short, tossed, sum(b[1] for b in stock)


def plan_for_day(s, location, day):
    """Return a DataFrame of hour -> pieces to cook for one location/day."""
    day = pd.Timestamp(day)
    hist = s[(s.location == location) & (s.date < day) &
             (s.date.dt.day_of_week == day.day_of_week)]
    recent_dates = sorted(hist.date.unique())[-WEEKS_OF_HISTORY:]
    hist = hist[hist.date.isin(recent_dates)]
    if hist.empty:
        raise SystemExit(f"No history for {location} on {day.day_name()}s.")

    target = hist.groupby("hour").demand.quantile(COVER_PERCENTILE).to_dict()
    cook_hours = [h for h in sorted(target) if h <= LAST_COOK_HOUR]

    # Walk through the day: before each hour, simulate the case with what's already
    # planned and cook just enough to cover that hour's expected sales with chicken
    # that's still inside the hold time. The last drop also covers the 9 PM tail.
    batches, rows = [], []
    for h in cook_hours:
        horizon = None if h == LAST_COOK_HOUR else h
        need = lambda b: sum(v for k, v in simulate(b, target, horizon)[0].items() if k >= h)
        pieces = 0
        while need(batches + split(h, pieces)) > 0.5 and pieces < 2 * FRYER_MAX:
            pieces += COOK_INCREMENT
        batches += split(h, pieces)
        rows.append({"hour": h, "cook": pieces, "expected_sales": round(target[h])})
    return pd.DataFrame(rows)


def drops(plan):
    """The plan as fryer drops: start COOK_MINUTES before each batch is needed."""
    out = []
    for r in plan.itertuples():
        for ready_min, size in split(r.hour, r.cook):
            ready = pd.Timestamp("2000-01-01") + pd.Timedelta(minutes=ready_min)
            out.append({"start": ready - pd.Timedelta(minutes=COOK_MINUTES), "ready": ready, "pieces": size})
    return pd.DataFrame(out)


def backtest(s, weeks=2):
    """Replay the last `weeks` of data: plan each day using only prior data, then run
    both the old schedule and the plan through the same minute-by-minute case
    (90-minute hold, oldest sells first) against what customers actually wanted."""
    last = s.date.max()
    days = pd.date_range(last - pd.Timedelta(days=7 * weeks - 1), last)
    old = [(h * 60, CURRENT_PIECES_PER_HOUR) for h in range(11, int(LAST_COOK_HOUR[:2]) + 1)]
    out = []
    for loc in s.location.unique():
        for d in days:
            plan = plan_for_day(s, loc, d)
            new = [b for r in plan.itertuples() for b in split(r.hour, r.cook)]
            actual = s[(s.location == loc) & (s.date == d)].set_index("hour").demand.to_dict()
            row = {"location": loc, "date": d.date()}
            for name, batches in (("old", old), ("new", new)):
                short, tossed, left = simulate(batches, actual)
                row[f"{name}_cooked"] = sum(n for _, n in batches)
                row[f"{name}_waste"] = tossed + left
                row[f"{name}_short_hours"] = sum(v > 0.5 for v in short.values())
            out.append(row)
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
    <li>More than {COOK_INCREMENT * 2} pieces in the case at a drop time <b>and the timer is under 60 min</b>? Cook {COOK_INCREMENT} less. Timer over 60? Cook the full drop: that chicken is about to go.</li>
    <li><b>Timer hits {HOLD_MINUTES} minutes: toss it.</b> No exceptions. The plan already expects this.</li>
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
