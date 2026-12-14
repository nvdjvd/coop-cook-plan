# Coop Chicken — hourly cook plan

Tells the fry station how many pieces of chicken to cook each hour, per location.

## Use it
Web app for the kitchen and owner:
```
pip install pandas streamlit
streamlit run app.py        # opens http://localhost:8501
```
- **Fry station view** (for a tablet at the fryer) shows only the next drop in big type, flashes red at drop time, and has one ✓ button. A "case is low" button (12 or fewer left) tells the cook to start a full 24 right away, instead of waiting to run out. It also logs the time, which gives us real sell-out data instead of a guess. The day's log downloads as a CSV. Use "Clock (for demos)" in the sidebar to jump to lunch, the afternoon or dinner.
- **Owner view** has the printable sheet, a "why these numbers" chart, the old-vs-new backtest, and an upload for next week's Toast export.
Command line:
```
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
- It walks through the day minute by minute: customers are spread evenly through each hour, the oldest chicken sells first, and anything held 90 minutes is tossed (Coop's hard line). Before each hour it cooks just enough to cover the 75th percentile of that hour's demand with chicken that's still sellable. Each drop is rounded up to 6 pieces.
- The backtest runs the old schedule and the plan through the same simulation. On the old schedule it reproduces Coop's real waste log within about 5%.
- No drops after 8 PM. The 8 PM drop also covers the 9 PM tail.
- The hourly need becomes fryer drops. Each drop starts 12 minutes before it's needed, and no drop is over 24 pieces. An hour that needs more gets a second drop at half past. (Confirmed with Dre: any size, any time, 12 min per batch, 24 max.)

All of these settings are constants at the top of `cook_plan.py`.

## Assumptions to confirm with Coop
- Holding chicken for an hour or two is acceptable. Today they hold it all day and discard at close.
- The 15% stockout bump is a placeholder. Fix it by logging the time they run out.

## AI transcript
`ai_transcripts/claude_code_session.txt` is the full Claude Code session: data analysis, inbox replies, and building this tool. One email address is redacted.
