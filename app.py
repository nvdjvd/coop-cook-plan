"""Coop Chicken cook plan — local web app.

    streamlit run app.py
"""
from pathlib import Path

import pandas as pd
import streamlit as st

import cook_plan as cp
from kitchen import kitchen_html

HERE = Path(__file__).parent
st.set_page_config(page_title="Coop Chicken · Cook Plan", page_icon="🍗", layout="wide")

st.markdown("""
<style>
.drop {font-size:30px; padding:10px 18px; border-bottom:2px solid #ddd; display:flex; justify-content:space-between}
.drop .n {font-weight:800; font-size:38px}
.drop.none .n {color:#aaa}
.total {font-size:22px; padding:10px 18px; background:#f3f3f3; display:flex; justify-content:space-between}
</style>""", unsafe_allow_html=True)


@st.cache_data
def load(file_bytes_or_path):
    return cp.estimate_demand(cp.load_sales(file_bytes_or_path))


# --- Sidebar ----------------------------------------------------------------
st.sidebar.title("🍗 Coop Chicken")
view = st.sidebar.radio("Who's using this?", ["🍳 Fry station", "📊 Owner"])
location = st.sidebar.radio("Location", ["Fishtown", "Northern Liberties"])

upload = None
if view == "📊 Owner":
    upload = st.sidebar.file_uploader("Weekly Toast export (hourly sales CSV)", type="csv")
s = load(upload if upload is not None else HERE / "data" / "toast_hourly_sales.csv")
default_day = s.date.max() + pd.Timedelta(days=1)

# --- Fry station: just the next drop, big ------------------------------------
if view == "🍳 Fry station":
    day = default_day
    with st.sidebar.expander("Demo clock"):
        demo = st.toggle("Pretend it's a different time", value=False)
        demo_t = st.time_input("Start the clock at", pd.Timestamp("2000-01-01 11:40").time(), step=300)
    plan = cp.plan_for_day(s, location, day)
    st.iframe(kitchen_html(plan, location, day,
                                 demo_t.hour * 60 + demo_t.minute if demo else None), height=1250)
    st.stop()

# --- Owner view ----------------------------------------------------------------
st.sidebar.caption(f"Data through {s.date.max():%a %b %-d, %Y}")
day = pd.Timestamp(st.sidebar.date_input("Day to plan", default_day))

tab_sheet, tab_why, tab_results = st.tabs(["Printable cook sheet", "Why these numbers", "Old vs. new"])

plan = cp.plan_for_day(s, location, day)

# --- Tab 1: the sheet the fry station follows --------------------------------
with tab_sheet:
    st.header(f"{location} — {day:%A, %B %-d}")
    left, right = st.columns([1, 1])
    with left:
        html = "<div class='total'><span>Start frying</span><span>Pieces</span></div>"
        for d in cp.drops(plan).itertuples():
            html += (f"<div class='drop'><span>{d.start:%-I:%M} "
                     f"<small style='font-size:16px;color:#888'>ready {d.ready:%-I:%M}</small></span>"
                     f"<span class='n'>{d.pieces}</span></div>")
        html += (f"<div class='total'><span>Total today</span><b>{plan.cook.sum()} pieces</b></div>"
                 f"<div class='total'><span>Old schedule</span><span>240 pieces</span></div>")
        st.markdown(html, unsafe_allow_html=True)
    with right:
        st.subheader("Rules for the fry station")
        st.markdown(f"""
- **Start each drop at the time shown.** It's ready {cp.COOK_MINUTES} minutes later.
- Times with no drop listed: skip them, the case already has enough.
- **Case empty before the next drop?** Cook {cp.COOK_INCREMENT} more right away and note the time.
- **More than {cp.COOK_INCREMENT * 2} pieces in the case at drop time?** Cook {cp.COOK_INCREMENT} less.
- Never more than {cp.FRYER_MAX} pieces in one drop. Busy hours get a second drop at half past.
- The last drop covers the 9 PM stragglers.
""")
        all_plans = {loc: cp.plan_for_day(s, loc, day) for loc in sorted(s.location.unique())}
        st.download_button("🖨️ Download printable sheet (both stores)",
                           cp.render_html(all_plans, day), file_name=f"cook_sheet_{day.date()}.html",
                           mime="text/html")

# --- Tab 2: what the plan is based on ----------------------------------------
with tab_why:
    st.header(f"What {location} sells on a typical {day:%A}")
    st.caption(f"Last {cp.WEEKS_OF_HISTORY} {day:%A}s. The plan cooks enough to cover a busier-than-average "
               f"day (3 out of 4 days), cumulative, so leftovers roll into the next hour.")
    hist = s[(s.location == location) & (s.date < day) & (s.date.dt.day_of_week == day.day_of_week)]
    hist = hist[hist.date.isin(sorted(hist.date.unique())[-cp.WEEKS_OF_HISTORY:])]
    chart = pd.DataFrame({
        "Old schedule (cooked)": pd.Series({h: cp.CURRENT_PIECES_PER_HOUR * (h <= cp.LAST_COOK_HOUR)
                                            for h in sorted(hist.hour.unique())}),
        "Avg sold": hist.groupby("hour").fried_chicken_pieces_sold.mean().round(1),
        "New plan (cooked)": plan.set_index("hour").cook,
    }).fillna(0)
    st.bar_chart(chart, stack=False, height=380)
    sold_out = hist.groupby("hour").sold_out.mean().mul(100).round(0)
    st.markdown("**How often the case ran empty under the old schedule (% of days):**")
    st.dataframe(sold_out[sold_out > 0].rename("% of days sold out").to_frame().T, hide_index=True)

# --- Tab 3: backtest ----------------------------------------------------------
with tab_results:
    st.header("If you'd used this the last 2 weeks")
    st.caption("Each day planned using only the data before it, then checked against what actually sold.")
    bt = cp.backtest(s)
    summ = bt.groupby("location")[["old_cooked", "new_cooked", "old_waste", "new_waste",
                                   "old_short_hours", "new_short_hours"]].sum()
    for loc, r in summ.iterrows():
        st.subheader(loc)
        c1, c2, c3 = st.columns(3)
        c1.metric("Pieces cooked", f"{r.new_cooked:,.0f}", f"{r.new_cooked - r.old_cooked:,.0f} vs. old", delta_color="inverse")
        c2.metric("Pieces thrown out", f"{r.new_waste:,.0f}", f"{r.new_waste - r.old_waste:,.0f} vs. old", delta_color="inverse")
        c3.metric("Hours the case ran empty", f"{r.new_short_hours:.0f}", f"{r.new_short_hours - r.old_short_hours:.0f} vs. old", delta_color="inverse")
    daily = bt[bt.location == location].set_index("date")[["old_waste", "new_waste"]]
    daily.columns = ["Thrown out — old", "Thrown out — new"]
    st.markdown(f"**{location}: pieces thrown out per day**")
    st.bar_chart(daily, stack=False, height=300)
