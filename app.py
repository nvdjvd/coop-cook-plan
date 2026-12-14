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
STORES = ["Fishtown", "Northern Liberties"]

# --- Fry station: just the next drop, big ------------------------------------
if view == "🍳 Fry station":
    location = st.sidebar.radio("Location", STORES)
    s = load(HERE / "data" / "toast_hourly_sales.csv")
    day = s.date.max() + pd.Timedelta(days=1)
    with st.sidebar.expander("Demo clock"):
        demo = st.toggle("Pretend it's a different time", value=False)
        demo_t = st.time_input("Start the clock at", pd.Timestamp("2000-01-01 11:40").time(), step=300)
    plan = cp.plan_for_day(s, location, day)
    st.iframe(kitchen_html(plan, location, day,
                           demo_t.hour * 60 + demo_t.minute if demo else None), height=1250)
    st.stop()

# --- Owner view ----------------------------------------------------------------
with st.sidebar.expander("Update sales data"):
    upload = st.file_uploader("Weekly Toast export (hourly sales CSV)", type="csv")
s = load(upload if upload is not None else HERE / "data" / "toast_hourly_sales.csv")
st.sidebar.caption(f"Sales data through {s.date.max():%a %b %-d, %Y}")
default_day = s.date.max() + pd.Timedelta(days=1)

tab_save, tab_sheet, tab_how = st.tabs(["💰 Savings", "🖨️ Cook sheet", "🔍 How it works"])

# --- Tab 1: what it's worth ----------------------------------------------------
with tab_save:
    bt = cp.backtest(s)
    weeks = bt.date.nunique() / 7
    tot = bt[["old_cooked", "new_cooked", "old_waste", "new_waste",
              "old_short_hours", "new_short_hours"]].sum() / weeks

    cost = st.number_input("Your cost per piece (chicken + breading + oil), $", 0.10, 5.00, 1.10, 0.05,
                           help="Change this to your real number and everything below updates.")
    saved_pcs = tot.old_cooked - tot.new_cooked
    st.markdown(f"## You'd save about **${saved_pcs * cost:,.0f} a week** "
                f"(≈ ${saved_pcs * cost * 52:,.0f} a year)")
    st.caption(f"Both stores. Based on replaying the last {weeks:.0f} weeks with the new plan, "
               f"each day planned only from data before it.")

    c1, c2, c3 = st.columns(3)
    c1.metric("Chicken cooked per week", f"{tot.new_cooked:,.0f} pcs",
              f"{tot.new_cooked - tot.old_cooked:,.0f} vs. today", delta_color="inverse")
    c2.metric("Thrown out per week", f"{tot.new_waste:,.0f} pcs",
              f"{tot.new_waste - tot.old_waste:,.0f} vs. today", delta_color="inverse")
    c3.metric("Times the case ran empty per week", f"{tot.new_short_hours:,.0f}",
              f"{tot.new_short_hours - tot.old_short_hours:,.0f} vs. today", delta_color="inverse")

    daily = bt.groupby("date")[["old_waste", "new_waste"]].sum()
    daily.index = pd.to_datetime(daily.index).strftime("%a %-m/%-d")
    daily.columns = ["Thrown out today", "Thrown out with the plan"]
    st.markdown("**Pieces thrown out each day, both stores**")
    st.bar_chart(daily, stack=False, height=280, sort=False)

    with st.expander("By store"):
        per = bt.groupby("location")[["old_cooked", "new_cooked", "old_waste", "new_waste"]].sum() / weeks
        per["$ saved / week"] = (per.old_cooked - per.new_cooked) * cost
        per.columns = ["Cooked/wk today", "Cooked/wk plan", "Tossed/wk today", "Tossed/wk plan", "$ saved / week"]
        st.dataframe(per.round(0), width="stretch")

# --- Tab 2: the printable sheet ----------------------------------------------
with tab_sheet:
    c1, c2 = st.columns(2)
    day = pd.Timestamp(c1.date_input("Day", default_day))
    location = c2.radio("Store", STORES, horizontal=True)
    plan = cp.plan_for_day(s, location, day)
    all_plans = {loc: cp.plan_for_day(s, loc, day) for loc in STORES}
    st.download_button("🖨️ Download printable sheet (both stores)", cp.render_html(all_plans, day),
                       file_name=f"cook_sheet_{day.date()}.html", mime="text/html")
    html = "<div class='total'><span>Start frying</span><span>Pieces</span></div>"
    for d in cp.drops(plan).itertuples():
        html += (f"<div class='drop'><span>{d.start:%-I:%M} "
                 f"<small style='font-size:16px;color:#888'>ready {d.ready:%-I:%M}</small></span>"
                 f"<span class='n'>{d.pieces}</span></div>")
    html += (f"<div class='total'><span>Total</span><b>{plan.cook.sum()} pieces</b></div>"
             f"<div class='total'><span>Old schedule</span><span>240 pieces</span></div>")
    st.markdown(html, unsafe_allow_html=True)

# --- Tab 3: details for the curious --------------------------------------------
with tab_how:
    st.markdown(f"""
**The plan in one line:** cook more right before lunch and dinner, much less in the afternoon and evening.

- Looks at the last {cp.WEEKS_OF_HISTORY} of the same weekday for each store, and cooks enough for a busier-than-average day.
- Leftovers in the case count toward the next drop, so nothing gets double-cooked.
- Each drop starts {cp.COOK_MINUTES} minutes before it's needed and is never more than {cp.FRYER_MAX} pieces.
- When the case ran empty in the past, we assume you'd have sold about {round((cp.STOCKOUT_BUMP - 1) * 100)}% more.
  The "case is low" button on the fry-station screen, and the "ran low at" line on the printed sheet, replace that guess with real data.
""")
    loc = st.radio("Store", STORES, horizontal=True, key="how_loc")
    p = cp.plan_for_day(s, loc, default_day)
    hist = s[(s.location == loc) & (s.date < default_day) & (s.date.dt.day_of_week == default_day.day_of_week)]
    hist = hist[hist.date.isin(sorted(hist.date.unique())[-cp.WEEKS_OF_HISTORY:])]
    chart = pd.DataFrame({
        "Cooked today": pd.Series({h: cp.CURRENT_PIECES_PER_HOUR * (h <= cp.LAST_COOK_HOUR)
                                   for h in sorted(hist.hour.unique())}),
        "Typically sold": hist.groupby("hour").fried_chicken_pieces_sold.mean().round(1),
        "Cooked with the plan": p.set_index("hour").cook,
    }).fillna(0)
    st.markdown(f"**{loc}, a typical {default_day:%A}: cooked vs. sold by hour**")
    st.bar_chart(chart, stack=False, height=320)
