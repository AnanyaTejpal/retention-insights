"""Generate a seeded synthetic product-analytics dataset and load it into DuckDB.

All data is synthetic. The patterns planted on purpose are the constants in the
"planted patterns" block below, and they are also listed in the README.

Usage:
    python generate_data.py            build app.duckdb
    python generate_data.py --charts   also save the README charts to images/
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "app.duckdb"
SQL_DIR = BASE_DIR / "sql"
IMAGE_DIR = BASE_DIR / "images"

SEED = 42
N_USERS = 50_000
START = pd.Timestamp("2025-01-01")
END = pd.Timestamp("2025-12-31 23:59:59")
N_DAYS = (END.normalize() - START).days + 1
DAY_SECONDS = 86_400

PLATFORMS = {"iOS": 0.38, "Android": 0.42, "Web": 0.20}
CHANNELS = {"organic": 0.35, "paid_social": 0.30, "referral": 0.12, "search": 0.23}
COUNTRIES = {"US": 0.36, "IN": 0.22, "GB": 0.12, "BR": 0.12, "DE": 0.10, "CA": 0.08}

# --- planted patterns -------------------------------------------------------
ONBOARDING_COMPLETION = {"iOS": 0.79, "Android": 0.57, "Web": 0.75}
CHANNEL_ACTIVITY = {"organic": 1.05, "paid_social": 0.75, "referral": 1.45, "search": 1.00}
EARLY_FEATURE_B_ACTIVITY = 1.90  # activity multiplier for feature_b use within 3 days
BUG_WEEK_START = pd.Timestamp("2025-06-16")  # a Monday
BUG_ACTIVITY = 0.35  # activity multiplier for users who signed up in the bug week
WEEKEND_ACTIVITY = 0.78
SIGNUP_GROWTH = 0.50  # daily signups end the year about 50% above where they began
# ----------------------------------------------------------------------------

EVENT_NAMES = [
    "signup", "onboarding_start", "onboarding_complete", "session_start",
    "feature_a_used", "feature_b_used", "feature_c_used", "invite_sent",
    "upgrade_to_premium", "cancel",
]
CODE = {name: code for code, name in enumerate(EVENT_NAMES)}


def _pick(rng: np.random.Generator, options: dict[str, float], size: int) -> np.ndarray:
    """Draw labels from a {label: probability} mapping."""
    return rng.choice(list(options), size=size, p=list(options.values()))


def _lookup(labels: np.ndarray, mapping: dict[str, float]) -> np.ndarray:
    """Map an array of labels to their numeric values."""
    return pd.Series(labels).map(mapping).to_numpy(dtype=float)


def _time_of_day(rng: np.random.Generator, size: int) -> np.ndarray:
    """Seconds after midnight, between 05:00 and 24:00, busiest in the afternoon."""
    return (5 * 3600 + rng.beta(2.2, 1.8, size) * 19 * 3600).astype(np.int64)


def generate_users(rng: np.random.Generator) -> pd.DataFrame:
    """Create one row per user, ordered by signup time."""
    days = pd.date_range(START, periods=N_DAYS)
    weight = 1 + SIGNUP_GROWTH * np.arange(N_DAYS) / N_DAYS
    weight = weight * np.where(days.day_of_week >= 5, 0.85, 1.0)
    per_day = rng.multinomial(N_USERS, weight / weight.sum())
    signup_day = np.repeat(np.arange(N_DAYS), per_day)
    # The 23:50 cap keeps the first session inside the data window on the last day.
    seconds = np.minimum(_time_of_day(rng, N_USERS), DAY_SECONDS - 600)
    signup_s = np.sort(signup_day * DAY_SECONDS + seconds)
    return pd.DataFrame({
        "user_id": np.arange(1, N_USERS + 1),
        "signup_s": signup_s,
        "platform": _pick(rng, PLATFORMS, N_USERS),
        "channel": _pick(rng, CHANNELS, N_USERS),
        "country": _pick(rng, COUNTRIES, N_USERS),
    })


def _active_days(
    rng: np.random.Generator, signup_day: np.ndarray, activity: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Return (user index, day index) for every active day after the signup day."""
    age = np.arange(N_DAYS)
    # Fast early decay plus a slow tail: steep in week 1, then flattening.
    curve = 0.021 + 0.034 * np.exp(-age / 35) + 0.13 * np.exp(-age / 4)
    weekday = pd.date_range(START, periods=N_DAYS).day_of_week.to_numpy()
    season = np.where(weekday >= 5, WEEKEND_ACTIVITY, 1.0)
    users, days = [], []
    # Chunking keeps the user x day probability matrix small in memory.
    for idx in np.array_split(np.arange(len(signup_day)), 25):
        ages = np.arange(N_DAYS)[None, :] - signup_day[idx, None]
        prob = curve[np.clip(ages, 0, None)] * season[None, :] * activity[idx, None]
        hit = (rng.random(prob.shape) < np.minimum(prob, 0.95)) & (ages >= 1)
        user_pos, day = np.nonzero(hit)
        users.append(idx[user_pos])
        days.append(day)
    return np.concatenate(users), np.concatenate(days)


def generate_events(rng: np.random.Generator, users: pd.DataFrame) -> pd.DataFrame:
    """Simulate every user's events and return them as one table."""
    n = len(users)
    signup_s = users["signup_s"].to_numpy()
    signup_day = signup_s // DAY_SECONDS
    channel = users["channel"].to_numpy()
    bug_day = (BUG_WEEK_START - START).days
    in_bug_week = (signup_day >= bug_day) & (signup_day < bug_day + 7)

    out: list[tuple[np.ndarray, int, np.ndarray]] = []

    def add(user_idx: np.ndarray, name: str, seconds: np.ndarray) -> None:
        out.append((user_idx, CODE[name], seconds.astype(np.int64)))

    # Signup day: signup, first session, onboarding.
    everyone = np.arange(n)
    add(everyone, "signup", signup_s)
    add(everyone, "session_start", signup_s + 2)
    started = rng.random(n) < _lookup(
        channel, {"organic": 0.91, "paid_social": 0.86, "referral": 0.94, "search": 0.90})
    start_s = signup_s + 5 + np.minimum(rng.lognormal(3.6, 0.9, n), 1800)
    completed = started & (
        rng.random(n) < _lookup(users["platform"].to_numpy(), ONBOARDING_COMPLETION))
    done_s = start_s + 30 + np.minimum(rng.lognormal(5.6, 0.7, n), 3600)
    add(everyone[started], "onboarding_start", start_s[started])
    add(everyone[completed], "onboarding_complete", done_s[completed])

    # Early feature_b users. Referral users are slightly more likely to be in this
    # group, which adds the kind of confounding a real product would have.
    p_early = np.where(completed, 0.26, 0.05) * np.where(channel == "referral", 1.25, 1.0)
    early_b = rng.random(n) < p_early
    early_day = rng.choice([0, 1, 2], size=n, p=[0.60, 0.25, 0.15])

    activity = (
        _lookup(channel, CHANNEL_ACTIVITY)
        * np.where(completed, 1.0, 0.45)
        * np.where(early_b, EARLY_FEATURE_B_ACTIVITY, 1.0)
        * np.where(in_bug_week, BUG_ACTIVITY, 1.0)
        * rng.lognormal(-0.18, 0.6, n)  # unexplained differences between people
    )

    # Later sessions, plus the session in which a day 1-2 feature_b use happens.
    act_user, act_day = _active_days(rng, signup_day, activity)
    late_b = np.flatnonzero(early_b & (early_day > 0) & (signup_day + early_day < N_DAYS))
    pairs = np.unique(np.concatenate([
        act_user * N_DAYS + act_day,
        late_b * N_DAYS + signup_day[late_b] + early_day[late_b],
    ]))
    n_sessions = 1 + rng.poisson(0.35, len(pairs))
    first_of_day = np.concatenate([[True], np.diff(np.repeat(pairs, n_sessions)) > 0])
    s_user = np.repeat(pairs // N_DAYS, n_sessions)
    s_day = np.repeat(pairs % N_DAYS, n_sessions)
    s_start = s_day * DAY_SECONDS + _time_of_day(rng, len(s_user))
    add(s_user, "session_start", s_start)

    # The signup session joins the feature step; its features come after onboarding.
    s_user = np.concatenate([everyone, s_user])
    s_day = np.concatenate([signup_day, s_day])
    s_base = np.concatenate([np.where(completed, done_s, signup_s + 60), s_start])
    first_of_day = np.concatenate([np.ones(n, bool), first_of_day])
    age = s_day - signup_day[s_user]
    engaged = np.where(completed[s_user], 1.0, 0.45)

    used_any = np.zeros(len(s_user), bool)
    feature_s = np.zeros(len(s_user))
    for name, rate in {"a": 0.42, "b": 0.10, "c": 0.14}.items():
        prob = rate * engaged
        if name == "b":
            # Early adopters keep using it; nobody else touches it before day 4, so
            # the 3-day split seen in the data is exactly the planted one.
            prob = np.where(early_b[s_user], 0.35, np.where(age <= 3, 0.0, prob))
            prob = np.where(early_b[s_user] & (age < early_day[s_user]), 0.0, prob)
            forced = early_b[s_user] & (age == early_day[s_user]) & first_of_day
            prob = np.where(forced, 1.0, prob)
        used = rng.random(len(s_user)) < prob
        when = s_base + 20 + rng.exponential(300, len(s_user)).clip(max=3000)
        add(s_user[used], f"feature_{name}_used", when[used])
        used_any |= used
        feature_s = np.where(used, np.maximum(feature_s, when), feature_s)

    invited = rng.random(len(s_user)) < np.where(channel[s_user] == "referral", 0.035, 0.018)
    add(s_user[invited], "invite_sent", s_base[invited] + rng.uniform(30, 900, invited.sum()))

    # Upgrades follow a feature use in the same session, at most once per user.
    p_up = 0.016 * np.where(early_b[s_user], 1.5, 1.0) * completed[s_user]
    upgraded = np.flatnonzero(used_any & (rng.random(len(s_user)) < p_up))
    first = (
        pd.DataFrame({"user": s_user[upgraded], "t": feature_s[upgraded] + 60})
        .sort_values("t").drop_duplicates("user"))
    up_user, up_s = first["user"].to_numpy(), first["t"].to_numpy()
    add(up_user, "upgrade_to_premium", up_s)
    cancels = rng.random(len(up_user)) < 0.35
    add(up_user[cancels], "cancel",
        up_s[cancels] + DAY_SECONDS * (1 + rng.exponential(75, cancels.sum())))

    events = pd.DataFrame({
        "user_id": np.concatenate([u for u, _, _ in out]) + 1,
        "event_code": np.concatenate([np.full(len(u), c, np.int8) for u, c, _ in out]),
        "event_s": np.concatenate([s for _, _, s in out]),
    })
    # Anything after the window has not been observed yet, so it is not recorded.
    events = events[events["event_s"] <= int((END - START).total_seconds())]
    return events.sort_values(["event_s", "user_id", "event_code"], ignore_index=True)


def _app_version(event_s: pd.Series) -> pd.Categorical:
    """App version by date: one minor release a month plus the buggy 6.1 release."""
    day = (event_s // DAY_SECONDS).to_numpy()
    dates = pd.date_range(START, periods=N_DAYS)
    labels = [f'{{"app_version": "{d.month}.0"}}' for d in dates]
    bug_day = (BUG_WEEK_START - START).days
    for d in range(bug_day, bug_day + 7):
        labels[d] = '{"app_version": "6.1"}'
    categories = sorted(set(labels))
    codes = np.array([categories.index(label) for label in labels])
    return pd.Categorical.from_codes(codes[day], categories=categories)


def check_integrity(con: duckdb.DuckDBPyConnection) -> None:
    """Raise if the stored data breaks a rule the analysis relies on."""
    checks = {
        "events before signup": """
            SELECT count(*) FROM events e JOIN users u USING (user_id)
            WHERE e.event_timestamp < u.signup_timestamp""",
        "events outside the window": """
            SELECT count(*) FROM events, data_window
            WHERE event_timestamp < data_start OR event_timestamp > data_end""",
        "users without exactly one signup": """
            SELECT count(*) FROM (
                SELECT u.user_id FROM users u
                LEFT JOIN events e ON e.user_id = u.user_id AND e.event_name = 'signup'
                GROUP BY 1 HAVING count(e.user_id) <> 1)""",
        "cancel without an earlier upgrade": """
            SELECT count(*) FROM events c WHERE event_name = 'cancel' AND NOT EXISTS (
                SELECT 1 FROM events p WHERE p.user_id = c.user_id
                AND p.event_name = 'upgrade_to_premium'
                AND p.event_timestamp < c.event_timestamp)""",
    }
    for label, query in checks.items():
        bad = con.execute(query).fetchone()[0]
        if bad:
            raise ValueError(f"Integrity check failed: {bad} {label}")


def build_database(db_path: Path = DB_PATH) -> None:
    """Generate the data and write it to a DuckDB file, replacing any old one."""
    rng = np.random.default_rng(SEED)
    users = generate_users(rng)
    events = generate_events(rng, users)

    # plan is the plan at the end of the window: premium if upgraded and not cancelled.
    codes = events.groupby("event_code")["user_id"].unique()
    premium = np.setdiff1d(codes[CODE["upgrade_to_premium"]], codes[CODE["cancel"]])
    users["plan"] = np.where(users["user_id"].isin(premium), "premium", "free")
    users["signup_timestamp"] = START + pd.to_timedelta(users["signup_s"], unit="s")
    events["event_timestamp"] = START + pd.to_timedelta(events["event_s"], unit="s")
    events["event_name"] = pd.Categorical.from_codes(events["event_code"], EVENT_NAMES)
    events["properties"] = _app_version(events["event_s"])

    # Build next to the target and swap, so a failed run never leaves half a database.
    tmp_path = db_path.with_suffix(".tmp")
    tmp_path.unlink(missing_ok=True)
    with duckdb.connect(str(tmp_path)) as con:
        con.register("users_df", users)
        con.register("events_df", events)
        con.execute("""
            CREATE TABLE users AS
            SELECT user_id::INTEGER AS user_id, signup_timestamp::TIMESTAMP AS signup_timestamp,
                   platform::VARCHAR AS platform, channel::VARCHAR AS channel,
                   country::VARCHAR AS country, plan::VARCHAR AS plan
            FROM users_df ORDER BY user_id""")
        con.execute("""
            CREATE TABLE events AS
            SELECT user_id::INTEGER AS user_id, event_name::VARCHAR AS event_name,
                   event_timestamp::TIMESTAMP AS event_timestamp,
                   properties::VARCHAR::JSON AS properties
            FROM events_df""")
        con.execute(
            "CREATE TABLE data_window AS "
            "SELECT ?::TIMESTAMP AS data_start, ?::TIMESTAMP AS data_end",
            [START.to_pydatetime(), END.to_pydatetime()])
        check_integrity(con)
    os.replace(tmp_path, db_path)


def save_charts() -> None:
    """Save static PNG charts of the key query results for the README."""
    import matplotlib
    matplotlib.use("Agg")  # no display needed
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap

    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        def run(name: str) -> pd.DataFrame:
            return con.execute((SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")).df()

        funnel, retention = run("funnel"), run("retention")
        adoption, activation = run("feature_adoption"), run("activation")

    IMAGE_DIR.mkdir(exist_ok=True)
    ink, muted, rule = "#1f2328", "#6b6b66", "#e6e6e1"
    plt.rcParams.update({
        # Segoe UI on Windows, Helvetica or Arial elsewhere, DejaVu Sans as the last resort.
        "font.family": "sans-serif",
        "font.sans-serif": ["Segoe UI", "Helvetica Neue", "Arial", "DejaVu Sans"],
        "font.size": 10, "text.color": ink, "axes.labelcolor": muted, "axes.labelsize": 10,
        "xtick.color": muted, "ytick.color": muted, "axes.edgecolor": "#c9c9c4",
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
        "axes.grid": True, "axes.grid.axis": "y", "grid.color": rule, "grid.linewidth": 0.8,
        "axes.axisbelow": True, "ytick.left": False, "legend.frameon": False,
        "figure.facecolor": "white", "axes.facecolor": "white"})
    # Same colours as the dashboard: one blue, orange only for problem spots.
    blue, orange, grey = "#2f5a96", "#e0703a", "#b9c1cc"
    blues = LinearSegmentedColormap.from_list("mist", ["#f5f7fa", "#c6d5ea", blue, "#1b3358"])

    def headline(ax: "plt.Axes", title: str, subtitle: str) -> None:
        """Bold title with a muted one-line explanation under it."""
        ax.set_title(title, loc="left", fontsize=14, fontweight="bold", pad=30, color=ink)
        ax.text(0, 1.03, subtitle, transform=ax.transAxes, fontsize=10, color=muted,
                va="bottom")

    def save(fig: "plt.Figure", name: str) -> None:
        fig.text(0.01, 0.01, "Synthetic data generated for this project", fontsize=8,
                 color=muted)
        fig.tight_layout(rect=(0, 0.03, 1, 1))
        fig.savefig(IMAGE_DIR / name, dpi=160)
        plt.close(fig)

    # 1. Funnel by platform
    data = funnel[funnel["segment_type"] == "platform"]
    steps = data.sort_values("step_order")["step"].unique()
    fig, ax = plt.subplots(figsize=(9, 4.5))
    for i, (name, color) in enumerate({"iOS": blue, "Web": grey, "Android": orange}.items()):
        rate = data[data["segment"] == name].sort_values("step_order")["overall_conversion"]
        bars = ax.bar(np.arange(len(steps)) + (i - 1) * 0.27, rate * 100, 0.25,
                      label=name, color=color)
        ax.bar_label(bars, fmt="%.0f", fontsize=8)
    ax.set_xticks(range(len(steps)), [s.replace("_", " ") for s in steps])
    ax.set_ylabel("% of signups reaching the step")
    headline(ax, "Android loses users at onboarding completion",
             "Share of each platform's signups that reach every funnel step")
    ax.legend(frameon=False)
    save(fig, "funnel_by_platform.png")

    # 2. Cohort retention heatmap (week 0 is always 100%, so it is left out)
    data = retention[(retention["segment_type"] == "cohort_week")
                     & (retention["week_number"] > 0)]
    grid = data.pivot(index="segment", columns="week_number", values="retention_rate")
    fig, ax = plt.subplots(figsize=(9, 9))
    mesh = ax.imshow(grid.to_numpy(dtype=float) * 100, aspect="auto", cmap=blues, vmin=0)
    ax.set_xticks(range(grid.shape[1]), grid.columns)
    ax.set_yticks(range(0, len(grid), 2), grid.index[::2], fontsize=8)
    ax.set_xlabel("Weeks since signup")
    ax.set_ylabel("Signup week (Monday)")
    headline(ax, "Weekly cohort retention: one cohort stands out",
             "Share of each signup week active N weeks later (week 0 = 100%, not shown)")
    ax.grid(False)
    ax.spines[:].set_visible(False)
    fig.colorbar(mesh, label="% of cohort active", shrink=0.6)
    save(fig, "retention_heatmap.png")

    # 3. Retention by channel
    data = retention[retention["segment_type"] == "channel"]
    colors = {"referral": blue, "organic": "#5f9a85", "search": grey, "paid_social": "#7d76b3"}
    fig, ax = plt.subplots(figsize=(9, 4.5))
    for name, color in colors.items():
        line = data[data["segment"] == name].sort_values("week_number")
        ax.plot(line["week_number"], line["retention_rate"] * 100, color=color, lw=2,
                label=name.replace("_", " "))
    ax.set_ylim(0, 100)
    ax.set_xlabel("Weeks since signup")
    ax.set_ylabel("% active in the week")
    headline(ax, "Referral users retain best, paid social worst",
             "Share of users active in each week after signup, by acquisition channel")
    ax.legend(frameon=False)
    save(fig, "retention_by_channel.png")

    # 4. Week-4 retention, early adopters vs everyone else
    data = adoption[adoption["population"] == "onboarded users"].sort_values("feature")
    pos = np.arange(len(data))
    fig, ax = plt.subplots(figsize=(9, 4.5))
    for shift, column, label, color in (
        (-0.19, "w4_retention_adopters_3d", "used within 3 days", blue),
        (0.19, "w4_retention_non_adopters_3d", "did not", grey),
    ):
        bars = ax.bar(pos + shift, data[column] * 100, 0.36, label=label, color=color)
        ax.bar_label(bars, fmt="%.1f%%", fontsize=9)
    ax.set_xticks(pos, data["feature"].str.replace("_", " ").str.title())
    ax.set_ylabel("Week-4 retention (%)")
    headline(ax, "Early feature B use goes with much higher retention",
             "Week-4 retention of onboarded users, by use of each feature within 3 days")
    ax.legend(frameon=False)
    save(fig, "feature_retention.png")

    # 5. Cohort anomaly
    data = activation.dropna(subset=["w4_retention"])
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.bar(pd.to_datetime(data["cohort_week"]), data["w4_retention"] * 100, width=5,
           color=np.where(data["is_anomalous"], orange, blue))
    cutoff = (data["avg_w4_retention"] - 2 * data["sd_w4_retention"]).iloc[0] * 100
    ax.axhline(cutoff, color="black", ls="--", lw=1)
    ax.annotate("2 SD below\naverage", (1, cutoff), xycoords=("axes fraction", "data"),
                xytext=(4, 0), textcoords="offset points", fontsize=9, va="center")
    ax.set_ylabel("Week-4 retention (%)")
    ax.set_xlabel("Signup week, 2025")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    headline(ax, "The flagged cohort is far below every other week",
             "Week-4 retention of each weekly signup cohort")
    save(fig, "cohort_anomaly.png")


def main() -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description="Build the synthetic app database.")
    parser.add_argument("--charts", action="store_true", help="also save README charts")
    args = parser.parse_args()
    build_database()
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        n_users = con.execute("SELECT count(*) FROM users").fetchone()[0]
        print(f"Built {DB_PATH.name}: {n_users:,} users")
        for name, count in con.execute(
                "SELECT event_name, count(*) FROM events GROUP BY 1 ORDER BY 2 DESC").fetchall():
            print(f"  {name:<20}{count:>10,}")
    if args.charts:
        save_charts()
        print(f"Saved charts to {IMAGE_DIR.name}/")


if __name__ == "__main__":
    main()
