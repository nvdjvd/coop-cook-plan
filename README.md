# Coop Chicken — hourly cook plan

Tells the fry station how many pieces of chicken to cook each hour, per location.

## Use it
```
pip install pandas
python cook_plan.py                    # plan for the day after the last date in the export
python cook_plan.py --date 2026-10-20  # plan a specific day
python cook_plan.py --sales path/to/next_weeks_export.csv
python cook_plan.py --backtest         # replay the last 2 weeks vs. the old fixed schedule
```
It prints the plan and writes `cook_sheet.html`, a printable sheet with one page per location for the kitchen lead.

## How it works
- The input is the Toast hourly export (`date,location,hour,fried_chicken_pieces_sold`).
- The tool looks at the last 6 weeks of the same weekday, for each location and hour.
- Sales were capped by the old schedule: the case was empty at lunch on many days. Hours that sold out are bumped up 15%, since real demand was higher than recorded sales.
- It cooks enough to cover the 75th percentile of demand, cumulatively, so leftovers carry into the next hour. Each drop is rounded up to a 6-piece basket.
- No drops after 8 PM. The 8 PM drop also covers the 9 PM tail.

All of these settings are constants at the top of `cook_plan.py`.

## Assumptions to confirm with Coop
- They can cook in 6-piece increments instead of fixed 24-piece batches.
- Holding chicken for an hour or two is acceptable. Today they hold it all day and discard at close.
- The 15% stockout bump is a placeholder. Fix it by logging the time they run out.
