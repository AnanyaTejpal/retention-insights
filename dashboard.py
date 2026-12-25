"""Retention Insights dashboard: where users drop off, who stays, and which features matter.

Run with:
    python -m streamlit run dashboard.py
"""

from __future__ import annotations

import datetime as dt
import html
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import generate_data

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "app.duckdb"
SQL_DIR = BASE_DIR / "sql"
QUERIES = ["stickiness", "funnel", "retention", "feature_adoption", "activation"]

# One blue for everything; orange is kept for problem spots only.
BLUE, ORANGE, GREEN, GREY, PURPLE = "#2f5a96", "#e0703a", "#5f9a85", "#b9c1cc", "#7d76b3"
LIGHT_BLUE, INK = "#9bb5d9", "#283240"
SEGMENT_COLORS = {
    "iOS": BLUE, "Android": ORANGE, "Web": GREY,
    "referral": BLUE, "organic": GREEN, "search": GREY, "paid_social": PURPLE,
    "all users": BLUE,
}
LABELS = {"paid_social": "paid social", "feature_a": "Feature A", "feature_b": "Feature B",
          "feature_c": "Feature C"}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&display=swap');
/* Icons keep their own font, so only text elements are switched to IBM Plex Sans. */
.stApp, .stApp p, .stApp h1, .stApp h2, .stApp h3, .stApp label, .stApp li,
.stApp input, .stApp button p, .hero, .kpi, .insight, .lead, .pill {
    font-family: 'IBM Plex Sans', sans-serif; }
.block-container { padding-top: 2.6rem; padding-bottom: 3rem; max-width: 1280px; }
header[data-testid="stHeader"] { background: transparent; }
header [data-testid="stToolbar"] { opacity: 0.6; }
[data-testid="stSidebar"] { border-right: 1px solid #e3e7ed; }
[data-testid="stSidebar"] h2 { font-size: 1.05rem; }

/* Header card with a blue edge. */
.hero { position: relative; overflow: hidden; background: #fff; border: 1px solid #e3e7ed;
        border-radius: 16px; padding: 1.3rem 1.6rem 1.2rem; margin-bottom: 1.2rem;
        box-shadow: 0 1px 2px rgba(40,50,64,.04), 0 10px 30px -18px rgba(47,90,150,.35); }
.hero::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 5px;
                background: #2f5a96; }
.hero .kicker { font-size: .72rem; font-weight: 600; letter-spacing: .12em;
                text-transform: uppercase; color: #2f5a96; margin-bottom: .3rem; }
.hero h1 { font-size: 2rem; font-weight: 700; margin: 0 0 .25rem 0; padding: 0;
           letter-spacing: -0.02em; color: #16233a; }
.hero p { margin: 0; opacity: .7; font-size: .95rem; }
.pills { margin-top: .8rem; display: flex; flex-wrap: wrap; gap: .45rem; }
.pill { font-size: .78rem; font-weight: 500; padding: .2rem .65rem; border-radius: 999px;
        border: 1px solid #e3e7ed; background: #fff; }
.pill.warn { color: #c45a26; }

/* Tabs as pill buttons. */
.stTabs [role="tablist"] { gap: .3rem; background: #e6ebf2; padding: .3rem;
                           border-radius: 12px; width: fit-content; }
.stTabs [data-testid="stTab"] { border-radius: 9px; padding: .45rem 1rem; margin: 0;
                                transition: background .2s; }
.stTabs [data-testid="stTab"]:hover { background: #dbe2ec; }
.stTabs [data-testid="stTab"][aria-selected="true"] {
    background: #2f5a96; box-shadow: 0 4px 12px -6px rgba(47,90,150,.7); }
.stTabs [data-testid="stTab"][aria-selected="true"] * { color: #fff !important; }
.stTabs .react-aria-SelectionIndicator { display: none; }

/* The headline finding on the overview, and the biggest fix next to it. */
.lead { display: grid; grid-template-columns: 1.6fr 1fr; gap: 1rem; margin: .4rem 0 1rem; }
@media (max-width: 900px) { .lead { grid-template-columns: 1fr; } }
.lead .k { font-size: .72rem; letter-spacing: .12em; text-transform: uppercase; font-weight: 600; }
.lead .main { background: linear-gradient(135deg, #2f5a96, #244a80); color: #fff;
              border-radius: 16px; padding: 1.4rem 1.6rem; }
.lead .main .k { opacity: .75; }
.lead .main .big { font-size: 2.3rem; font-weight: 700; line-height: 1.15; margin: .35rem 0 .5rem;
                   letter-spacing: -0.02em; }
.lead .main .big span { color: #ffd2b8; }
.lead .main .sub { font-size: .95rem; opacity: .88; }
.lead .fix { background: #fff; border: 1px solid #f1d5c4; border-left: 4px solid #e0703a;
             border-radius: 16px; padding: 1.2rem 1.3rem; }
.lead .fix .k { color: #c45a26; }
.lead .fix .num { font-size: 2.2rem; font-weight: 700; color: #c45a26; margin: .3rem 0 .2rem;
                  letter-spacing: -0.02em; }
.lead .fix .sub { font-size: .9rem; color: #4a5464; }

.kpis { display: grid; grid-template-columns: repeat(var(--cols), 1fr);
        gap: .8rem; margin: .4rem 0 1.2rem 0; }
@media (max-width: 900px) { .kpis { grid-template-columns: repeat(2, 1fr); } }
.kpi { padding: 1rem 1.1rem; border-radius: 12px; border: 1px solid #e3e7ed; background: #fff;
       box-shadow: 0 1px 2px rgba(40,50,64,.04), 0 6px 18px -10px rgba(40,50,64,.12); }
.kpi .label { font-size: .82rem; font-weight: 500; opacity: .7; }
.kpi .value { font-size: 1.7rem; font-weight: 600; margin-top: .2rem; letter-spacing: -0.02em;
              color: #16233a; }
.kpi .value.text { font-size: 1.2rem; line-height: 1.3; margin-top: .45rem; }
.kpi .note { font-size: .82rem; opacity: .72; margin-top: .1rem; }
.kpi svg { display: block; margin-top: .5rem; }

.section { margin: .6rem 0 .2rem 0; }
.section h3 { font-size: 1.15rem; font-weight: 600; margin: 0; padding: 0; }
.section p { margin: .15rem 0 0 0; opacity: .72; font-size: .9rem; }

.insight { padding: 1.1rem 1.3rem; border-radius: 12px; margin-bottom: .9rem; background: #fff;
           border: 1px solid #e3e7ed; border-left: 3px solid var(--accent);
           box-shadow: 0 1px 2px rgba(40,50,64,.04), 0 6px 18px -10px rgba(40,50,64,.12); }
.insight .tag { font-size: .75rem; font-weight: 600; text-transform: uppercase;
                letter-spacing: .07em; color: var(--accent); }
.insight .headline { font-size: 1.15rem; font-weight: 600; margin: .25rem 0 .35rem 0; }
.insight .body { opacity: .85; font-size: .93rem; line-height: 1.5; }
.insight .action { margin-top: .55rem; font-size: .9rem; }
.insight .action b { color: var(--accent); }

/* Charts sit on white cards so they lift off the grey page. */
[data-testid="stVerticalBlockBorderWrapper"] { background: #fff; border-color: #e3e7ed !important;
    border-radius: 12px !important;
    box-shadow: 0 1px 2px rgba(40,50,64,.04), 0 6px 18px -10px rgba(40,50,64,.12); }
</style>
"""


@st.cache_resource(show_spinner="Building the synthetic database (first run only)...")
def ensure_database() -> Path:
    """Create app.duckdb if it is missing, for example on a fresh clone or deploy."""
    if not DB_PATH.exists():
        generate_data.build_database(DB_PATH)
    return DB_PATH


@st.cache_data
def load_filter_options() -> dict[str, list]:
    """Return the available platforms, channels and signup date limits."""
    with duckdb.connect(str(ensure_database()), read_only=True) as con:
        platforms = con.execute("SELECT DISTINCT platform FROM users ORDER BY 1").fetchall()
        channels = con.execute("SELECT DISTINCT channel FROM users ORDER BY 1").fetchall()
        dates = con.execute(
            "SELECT min(signup_timestamp)::DATE, max(signup_timestamp)::DATE FROM users"
        ).fetchone()
    return {
        "platforms": [row[0] for row in platforms],
        "channels": [row[0] for row in channels],
        "dates": list(dates),
    }


@st.cache_data(show_spinner="Running the SQL files...", max_entries=50)
def run_queries(
    platforms: tuple[str, ...], channels: tuple[str, ...], start: dt.date, end: dt.date
) -> dict[str, pd.DataFrame]:
    """Run every SQL file for the users who match the filters.

    The files read tables called users, events and data_window. Building filtered
    copies under those names in memory lets the same SQL run here and on its own.
    """
    with duckdb.connect() as con:
        db_file = str(ensure_database()).replace("'", "''")
        con.execute(f"ATTACH '{db_file}' AS app (READ_ONLY)")
        con.execute(
            """
            CREATE TABLE users AS
            SELECT * FROM app.users
            WHERE platform IN (SELECT unnest(?::VARCHAR[]))
                AND channel IN (SELECT unnest(?::VARCHAR[]))
                AND signup_timestamp::DATE BETWEEN ?::DATE AND ?::DATE
            """,
            [list(platforms), list(channels), start, end],
        )
        con.execute("CREATE TABLE events AS SELECT * FROM app.events SEMI JOIN users USING (user_id)")
        con.execute("CREATE TABLE data_window AS SELECT * FROM app.data_window")
        return {
            name: con.execute((SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")).df()
            for name in QUERIES
        }


# --- small presentation helpers ------------------------------------------------

def pct(value: float, digits: int = 1) -> str:
    """Format a share as a percentage, or n/a when there is no data."""
    return "n/a" if pd.isna(value) else f"{value:.{digits}%}"


def label(name: str) -> str:
    """Readable name for a segment or feature."""
    return LABELS.get(name, name)


def section(title: str, subtitle: str = "") -> None:
    """A heading with a one-line explanation under it."""
    sub = f"<p>{html.escape(subtitle)}</p>" if subtitle else ""
    st.markdown(f'<div class="section"><h3>{html.escape(title)}</h3>{sub}</div>',
                unsafe_allow_html=True)


def sparkline(values: pd.Series, color: str) -> str:
    """A small inline SVG trend line for a KPI card."""
    vals = [float(v) for v in values if pd.notna(v)]
    if len(vals) < 2:
        return ""
    low, span = min(vals), (max(vals) - min(vals)) or 1.0
    points = " ".join(f"{i / (len(vals) - 1) * 100:.1f},{28 - (v - low) / span * 24:.1f}"
                      for i, v in enumerate(vals))
    return ('<svg viewBox="0 0 100 30" preserveAspectRatio="none" width="100%" height="30">'
            f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2" '
            'vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>')


def kpi_row(cards: list[tuple]) -> None:
    """Render KPI cards from (label, value, note, accent colour[, trend series]) tuples."""
    # Words get a smaller font than numbers so long values still fit the card.
    items = "".join(
        f'<div class="kpi" style="--accent:{card[3]}">'
        f'<div class="label">{html.escape(card[0])}</div>'
        f'<div class="value{" text" if card[1][:1].isalpha() else ""}">'
        f'{html.escape(card[1])}</div>'
        f'<div class="note">{html.escape(card[2])}</div>'
        f'{sparkline(card[4], card[3]) if len(card) > 4 else ""}</div>'
        for card in cards)
    # Six cards read better as one row of six than as five plus an orphan.
    cols = len(cards) if len(cards) <= 6 else 4
    st.markdown(f'<div class="kpis" style="--cols:{cols}">{items}</div>', unsafe_allow_html=True)


def insight_card(tag: str, headline: str, body: str, action: str, color: str) -> None:
    """A finding with its evidence and the recommended action."""
    st.markdown(
        f'<div class="insight" style="--accent:{color}"><div class="tag">{html.escape(tag)}</div>'
        f'<div class="headline">{html.escape(headline)}</div>'
        f'<div class="body">{html.escape(body)}</div>'
        f'<div class="action"><b>Action:</b> {html.escape(action)}</div></div>',
        unsafe_allow_html=True)


def style(fig: go.Figure, y_title: str = "", x_title: str = "", height: int = 380) -> go.Figure:
    """Apply the shared chart look: no chart title (the section has one), quiet axes."""
    fig.update_layout(
        height=height, margin=dict(l=8, r=8, t=16, b=8), legend_title_text="",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        yaxis_title=y_title, xaxis_title=x_title, hoverlabel=dict(font_size=13),
        font=dict(family="IBM Plex Sans, sans-serif", color=INK), bargap=0.25,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    fig.update_xaxes(showgrid=False, automargin=True)
    fig.update_yaxes(gridcolor="rgba(40,50,64,0.07)", zeroline=False, automargin=True)
    return fig


def chart(fig: go.Figure) -> None:
    """Show a chart inside a bordered card."""
    with st.container(border=True):
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False},
                        theme=None)


# --- tabs -------------------------------------------------------------------------

def show_overview(data: dict[str, pd.DataFrame]) -> None:
    """Headline numbers and active users over time."""
    daily = data["stickiness"]
    funnel = data["funnel"].query("segment_type == 'all'").set_index("step")
    overall = data["retention"].query("segment_type == 'all'").set_index("week_number")
    latest = daily.iloc[-1]
    signups = funnel.loc["signup", "users"]
    upgraded = funnel.loc["upgrade", "users"]
    lost = funnel.loc["onboarding_start", "users"] - funnel.loc["onboarding_complete", "users"]
    st.markdown(
        '<div class="lead"><div class="main"><div class="k">The headline</div>'
        f'<div class="big">{signups:,} signed up. <span>{upgraded:,}</span> upgraded.</div>'
        f'<div class="sub">{pct(upgraded / signups)} of signups became paying users.</div></div>'
        '<div class="fix"><div class="k">Biggest fix</div>'
        f'<div class="num">{lost:,}</div><div class="sub">people started onboarding and never '
        "finished it. See the Funnel tab.</div></div></div>", unsafe_allow_html=True)

    full = daily[daily["has_full_mau_window"]]
    kpi_row([
        ("Signups", f"{signups:,}", "users in the selection", BLUE),
        # Weekly points keep the trend lines smooth.
        ("Monthly active", f"{latest['mau']:,}", "30 days to the last date", BLUE,
         daily["mau"].iloc[::7]),
        ("DAU / MAU", pct(latest["dau_mau_7d_avg"]), "7-day average, last date", BLUE,
         full["dau_mau_7d_avg"].iloc[::7]),
        ("Onboarded", pct(funnel.loc["onboarding_complete", "overall_conversion"]),
         "of signups finished onboarding", ORANGE),
        ("Week-1 retention", pct(overall["retention_rate"].get(1, float("nan"))),
         "active 7-13 days after signup", BLUE),
        ("Week-4 retention", pct(overall["retention_rate"].get(4, float("nan"))),
         "active 28-34 days after signup", BLUE, overall["retention_rate"].iloc[1:13]),
    ])

    left, right = st.columns([3, 2], gap="medium")
    with left:
        section("Active users", "Distinct users with at least one session")
        fig = go.Figure()
        for column, name, color in (("mau", "MAU (30 days)", BLUE), ("wau", "WAU (7 days)", PURPLE),
                                    ("dau", "DAU", LIGHT_BLUE)):
            fig.add_scatter(x=daily["activity_date"], y=daily[column], name=name,
                            line=dict(color=color, width=2.2))
        fig.update_traces(hovertemplate="%{y:,}")
        fig.update_layout(hovermode="x unified")
        chart(style(fig, "Users"))
    with right:
        section("Stickiness", "DAU / MAU, 7-day average (from day 30)")
        fig = px.area(full, x="activity_date", y="dau_mau_7d_avg", color_discrete_sequence=[BLUE])
        fig.update_traces(hovertemplate="%{x|%d %b}: %{y:.1%}<extra></extra>", line_width=2)
        fig.update_yaxes(tickformat=".0%", rangemode="tozero")
        chart(style(fig, "DAU / MAU"))
    st.caption("All figures cover only the users who match the sidebar filters.")


def show_funnel(data: dict[str, pd.DataFrame]) -> None:
    """Signup-to-upgrade funnel, overall and by segment."""
    funnel = data["funnel"]
    total = funnel.query("segment_type == 'all'").reset_index(drop=True)

    worst = total.dropna(subset=["users_lost"]).sort_values("users_lost").iloc[-2]
    kpi_row([
        ("Reached upgrade", pct(total["overall_conversion"].iloc[-1]), "of all signups", BLUE),
        ("Lost before onboarding ends", f"{total['users'][0] - total['users'][2]:,}",
         "users who signed up but never finished", ORANGE),
        ("Leakiest step before upgrade", worst["step"].replace("_", " "),
         f"{pct(worst['step_drop_off'])} of the previous step lost", PURPLE),
    ])

    left, right = st.columns([1, 1], gap="medium")
    with left:
        section("All selected users", "Strict, time-ordered funnel")
        fig = go.Figure(go.Funnel(
            y=total["step"].str.replace("_", " ").str.capitalize(), x=total["users"],
            textinfo="value+percent initial",
            textposition=["inside"] * (len(total) - 1) + ["outside"],
            texttemplate="%{value:,}<br>%{percentInitial:.1%}",
            textfont=dict(color=["white"] * (len(total) - 1) + [INK]),
            marker=dict(color=[ORANGE if step == "onboarding_complete" else BLUE
                               for step in total["step"]]),
            connector=dict(fillcolor="rgba(128,128,128,0.12)")))
        fig = style(fig, height=420)
        fig.update_yaxes(automargin=True)
        chart(fig)
    with right:
        section("Step conversion by segment", "Share of the previous step that continues")
        by = st.segmented_control("Compare by", ["platform", "channel"], default="platform",
                                  key="funnel_by", label_visibility="collapsed") or "platform"
        segments = funnel[funnel["segment_type"] == by].copy()
        segments["segment"] = segments["segment"].map(label)
        segments["step"] = segments["step"].str.replace("_", " ")
        colors = {label(k): v for k, v in SEGMENT_COLORS.items()}
        fig = px.bar(segments[segments["step_order"] > 1], x="step", y="step_conversion",
                     color="segment", barmode="group", color_discrete_map=colors)
        fig.update_traces(hovertemplate="%{x}: %{y:.1%}<extra>%{fullData.name}</extra>")
        fig.update_yaxes(tickformat=".0%", range=[0, 1])
        chart(style(fig, "Step conversion", height=375))

    with st.expander("Full funnel table"):
        table = funnel[funnel["segment_type"] == by][[
            "segment", "step", "users", "users_lost", "step_conversion", "step_drop_off",
            "overall_conversion"]]
        st.dataframe(
            table, hide_index=True, width="stretch",
            column_config={
                "users": st.column_config.NumberColumn("Users", format="localized"),
                "users_lost": st.column_config.NumberColumn("Lost", format="localized"),
                "step_conversion": st.column_config.ProgressColumn(
                    "Step conversion", format="percent", min_value=0, max_value=1),
                "step_drop_off": st.column_config.NumberColumn("Drop-off", format="percent"),
                "overall_conversion": st.column_config.ProgressColumn(
                    "Of signups", format="percent", min_value=0, max_value=1)})
    st.caption("Recent signups have had less time to upgrade, so the last step is "
               "understated for them.")


def show_retention(data: dict[str, pd.DataFrame]) -> None:
    """Cohort heatmap and retention curves by segment."""
    retention = data["retention"]
    # Week 0 is 100% by definition and would wash out the colour scale.
    cohorts = retention[(retention["segment_type"] == "cohort_week")
                        & (retention["week_number"] > 0)]
    if cohorts.empty:
        st.info("No selected cohort is old enough yet. Choose an earlier signup range.")
        return

    section("Weekly cohort retention",
            "Share of each signup week active N weeks later; hover for exact values")
    grid = cohorts.pivot(index="segment", columns="week_number", values="retention_rate")
    fig = px.imshow(grid, color_continuous_scale=["#f5f7fa", "#c6d5ea", BLUE, "#1b3358"],
                    aspect="auto", zmin=0)
    fig.update_yaxes(type="category", autorange="reversed")
    fig.update_xaxes(dtick=1, side="top", range=[grid.columns.min() - 0.5, grid.columns.max() + 0.5])
    fig.update_coloraxes(colorbar=dict(tickformat=".0%", thickness=12, title="", x=1.13))
    fig.update_traces(xgap=2, ygap=2,
                      hovertemplate="Cohort %{y}<br>Week %{x}: %{z:.1%}<extra></extra>")
    flagged = data["activation"].query("is_anomalous")
    for week in flagged["cohort_week"]:
        fig.add_annotation(x=1, xref="paper", y=f"{week:%Y-%m-%d}", text="flagged cohort",
                           showarrow=False, xanchor="left", xshift=6,
                           font=dict(color=ORANGE, size=12))
    fig = style(fig, "Signup week (Monday)", "Weeks since signup",
                height=max(320, 15 * len(grid) + 90))
    fig.update_layout(margin=dict(r=110))
    chart(fig)

    section("Retention curves", "Weeks 0 to 12 for every user old enough to measure")
    by = st.segmented_control("Retention by", ["channel", "platform"], default="channel",
                              key="retention_by", label_visibility="collapsed") or "channel"
    curves = retention[retention["segment_type"] == by].copy()
    curves["segment"] = curves["segment"].map(label)
    colors = {label(k): v for k, v in SEGMENT_COLORS.items()}
    fig = px.line(curves, x="week_number", y="retention_rate", color="segment",
                  color_discrete_map=colors, markers=True)
    fig.update_traces(line_width=2.4, marker_size=6,
                      hovertemplate="Week %{x}: %{y:.1%}<extra>%{fullData.name}</extra>")
    fig.update_yaxes(tickformat=".0%", range=[0, 0.5])
    fig.update_xaxes(dtick=1)
    chart(style(fig, "Active users", "Weeks since signup"))
    st.caption("Week 0 is 100% by definition and is cut off by the axis; the drop to week 1 "
               "is the biggest loss.")


def show_features(data: dict[str, pd.DataFrame]) -> None:
    """Feature adoption and the retention gap between adopters and others."""
    population = st.segmented_control(
        "Population", ["onboarded users", "all users"], default="onboarded users",
        key="population") or "onboarded users"
    table = data["feature_adoption"].query("population == @population").copy()
    table["feature"] = table["feature"].map(label)

    ranked = table.dropna(subset=["retention_ratio_3d"]).sort_values("retention_ratio_3d")
    best = ranked["feature"].iloc[-1] if len(ranked) else None
    kpi_row([(f"{row.feature} early users",
              "n/a" if pd.isna(row.retention_ratio_3d) else f"{row.retention_ratio_3d:.2f}x",
              f"week-4 retention vs non-users ({pct(row.w4_retention_adopters_3d)} vs "
              f"{pct(row.w4_retention_non_adopters_3d)})",
              BLUE if row.feature == best else GREY)
             for row in table.itertuples()])

    left, right = st.columns(2, gap="medium")
    with left:
        section("Adoption after signup", "Share of users who used each feature")
        adoption = table.melt("feature", ["pct_adopted_7d", "pct_adopted_30d"],
                              var_name="window", value_name="share")
        adoption["window"] = adoption["window"].map(
            {"pct_adopted_7d": "within 7 days", "pct_adopted_30d": "within 30 days"})
        fig = px.bar(adoption, x="feature", y="share", color="window", barmode="group",
                     text_auto=".0%", color_discrete_sequence=["#c6d5ea", BLUE])
        fig.update_traces(textposition="outside", cliponaxis=False)
        fig.update_yaxes(tickformat=".0%", rangemode="tozero")
        chart(style(fig, "Users"))
    with right:
        section("Week-4 retention", "Used within 3 days of signup vs did not")
        gap = table.melt("feature", ["w4_retention_adopters_3d", "w4_retention_non_adopters_3d"],
                         var_name="group", value_name="retention")
        gap["group"] = gap["group"].map({"w4_retention_adopters_3d": "used within 3 days",
                                         "w4_retention_non_adopters_3d": "did not"})
        fig = px.bar(gap, x="feature", y="retention", color="group", barmode="group",
                     text_auto=".1%", color_discrete_sequence=[BLUE, GREY])
        fig.update_traces(textposition="outside", cliponaxis=False)
        fig.update_yaxes(tickformat=".0%", rangemode="tozero")
        chart(style(fig, "Active in week 4"))
    st.info("This is a correlation. Keen users explore more and also stay longer, so an "
            "experiment is needed before crediting a feature with better retention.",
            icon=":material/science:")


def show_insights(data: dict[str, pd.DataFrame]) -> None:
    """Findings recalculated from the current selection."""
    funnel, retention, cohorts = data["funnel"], data["retention"], data["activation"]
    st.caption("Every number below is recalculated for the selected users.")
    left, right = st.columns(2, gap="medium")
    cards: list[tuple] = []

    onboarding = funnel[(funnel["segment_type"] == "platform")
                        & (funnel["step"] == "onboarding_complete")
                        ].dropna(subset=["step_conversion"]).sort_values("step_conversion")
    if len(onboarding) > 1:
        low, high = onboarding.iloc[0], onboarding.iloc[-1]
        cards.append(("Funnel", f"{low['segment']} loses users inside onboarding",
                      f"{pct(low['step_conversion'])} of {low['segment']} users who start "
                      f"onboarding finish it, against {pct(high['step_conversion'])} on "
                      f"{high['segment']}.",
                      f"Instrument each onboarding screen on {low['segment']} and fix the "
                      "one where users leave.", ORANGE))

    week_4 = retention[(retention["segment_type"] == "channel")
                       & (retention["week_number"] == 4)].sort_values("retention_rate")
    if len(week_4) > 1:
        low, high = week_4.iloc[0], week_4.iloc[-1]
        cards.append(("Channels", f"{label(high['segment']).capitalize()} users retain best",
                      f"Week-4 retention is {pct(high['retention_rate'])} for "
                      f"{label(high['segment'])} and {pct(low['retention_rate'])} for "
                      f"{label(low['segment'])}.",
                      "Compare channels on cost per retained user, not cost per signup.", BLUE))

    top = data["feature_adoption"].query("population == 'onboarded users'").dropna(
        subset=["retention_ratio_3d"]).sort_values("retention_ratio_3d")
    if not top.empty:
        best = top.iloc[-1]
        cards.append(("Features", f"Early {label(best['feature'])} use goes with staying",
                      f"Onboarded users who tried it within 3 days: "
                      f"{pct(best['w4_retention_adopters_3d'])} active in week 4, against "
                      f"{pct(best['w4_retention_non_adopters_3d'])}. Correlation, not proof.",
                      "Randomly prompt half of new users to try it and compare week-4 "
                      "retention.", BLUE))

    flagged = cohorts[cohorts["is_anomalous"]]
    if flagged.empty:
        cards.append(("Cohorts", "No unusual signup week",
                      "No weekly cohort is more than 2 standard deviations below average.",
                      "Keep monitoring week-4 retention for each new cohort.", BLUE))
    for row in flagged.itertuples():
        cards.append(("Cohorts", f"The week of {row.cohort_week:%d %b %Y} went wrong",
                      f"Week-4 retention was {pct(row.w4_retention)}, against an average of "
                      f"{pct(row.avg_w4_retention)} ({row.z_score:.1f} standard deviations).",
                      "Alert on early retention by app version and roll releases out in "
                      "stages.", ORANGE))

    for i, card in enumerate(cards):
        with (left if i % 2 == 0 else right):
            insight_card(*card)

    full = cohorts[cohorts["seen_30d"]]
    if not full.empty:
        section("Time to first feature use",
                "Minutes from signup, for users who used a feature within 30 days (log scale)")
        fig = go.Figure()
        for column, name, color in (("median_minutes", "median", BLUE),
                                    ("p75_minutes", "p75", PURPLE), ("p90_minutes", "p90", LIGHT_BLUE)):
            fig.add_scatter(x=full["cohort_week"], y=full[column], name=name, mode="lines+markers",
                            line=dict(color=color, width=2), marker_size=5)
        ticks = {10: "10 min", 60: "1 hour", 1440: "1 day", 10080: "1 week",
                 43200: "30 days"}
        fig.update_yaxes(type="log", tickvals=list(ticks), ticktext=list(ticks.values()))
        fig.update_traces(hovertemplate="%{x|%d %b}: %{y:,.0f} min")
        chart(style(fig, "Minutes", "Signup week"))


def main() -> None:
    """Lay out the page."""
    st.set_page_config(page_title="Retention Insights", page_icon=":material/insights:",
                       layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)

    options = load_filter_options()
    with st.sidebar:
        st.header("Filters")
        platforms = st.multiselect("Platform", options["platforms"], options["platforms"])
        channels = st.multiselect("Channel", options["channels"], options["channels"],
                                  format_func=label)
        first, last = options["dates"]
        dates = st.date_input("Signup date range", (first, last), min_value=first, max_value=last)
        st.caption("Filters choose which users are included. Their full history is then used.")
        st.divider()
        with st.expander("About the data"):
            st.markdown("Synthetic events for 50,000 users of a fictional app in 2025, stored "
                        "in DuckDB. Every chart comes from one of the five SQL files in "
                        "`sql/`, run on the filtered users.")

    period = (f"{dates[0]:%d %b %Y} to {dates[1]:%d %b %Y}" if len(dates) == 2
              else "choose an end date")
    st.markdown(
        '<div class="hero"><div class="kicker">Product analytics &middot; SQL on DuckDB</div>'
        '<h1>Retention Insights</h1>'
        "<p>Funnel, retention and feature analysis of a fictional app: where people leave, "
        "who stays, and what to do about it.</p><div class=\"pills\">"
        '<span class="pill warn">Synthetic data</span>'
        f'<span class="pill">Signups {html.escape(period)}</span>'
        f'<span class="pill">{len(platforms)} of {len(options["platforms"])} platforms</span>'
        f'<span class="pill">{len(channels)} of {len(options["channels"])} channels</span>'
        "</div></div>", unsafe_allow_html=True)

    if not platforms or not channels:
        st.info("Select at least one platform and one channel.")
        st.stop()
    # The date widget returns a single date while the user is still picking the range.
    if len(dates) != 2:
        st.info("Select an end date to complete the range.")
        st.stop()

    data = run_queries(tuple(platforms), tuple(channels), *dates)
    if data["activation"].empty:
        st.info("No users match these filters.")
        st.stop()

    views = {
        ":material/dashboard: Overview": show_overview,
        ":material/filter_alt: Funnel": show_funnel,
        ":material/grid_on: Retention heatmap": show_retention,
        ":material/star: Feature adoption": show_features,
        ":material/lightbulb: Insights": show_insights,
    }
    for tab, view in zip(st.tabs(list(views)), views.values()):
        with tab:
            view(data)


if __name__ == "__main__":
    main()
