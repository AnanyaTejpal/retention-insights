# Retention Insights

**Live dashboard:** https://retention-insights.streamlit.app/

Product analytics on 50,000 app users: where the signup funnel leaks, who comes back, and which early behaviour goes with staying. Built with SQL on DuckDB and a Streamlit dashboard.

**SQL** · **DuckDB** · **Python** · **Streamlit** · **Plotly** · **pandas**

| Onboarding completion | Week-1 retention | Week-4 retention | Best channel (week 4) | Flagged cohort |
| :---: | :---: | :---: | :---: | :---: |
| **Android 57% vs iOS 79%** | **27.7%** | **18.4%** | **Referral 25.7%** | **16 Jun 2025: 6.8%** |

**Contents:** [Business problem](#business-problem) · [Key findings](#key-findings) · [Dashboard](#dashboard) · [How to run](#how-to-run) · [SQL skills](#sql-skills-demonstrated) · [Deploy](#deploy-to-streamlit-community-cloud)

> **All data here is synthetic.** `generate_data.py` creates it with a fixed random seed. The findings below show that the analysis can recover patterns I planted; they say nothing about a real product. Planted on purpose:
>
> - Android users complete onboarding less often than iOS and Web users.
> - Users who use feature B within 3 days of signup are more active afterwards.
> - The signup week of 2025-06-16 hit a "release bug" (app version 6.1) and is far less active.
> - Referral users are the most active channel and paid social users the least.
> - Activity decays steeply in week 1 and then flattens, weekends are quieter, and signups grow through the year.

## Business problem

Where do users drop off in the app, which users retain best, which features drive retention, and what should the product team do about it?

## Key findings

All numbers come from running the files in `sql/` on the generated database (50,000 users, 727,351 events, calendar year 2025).

### 1. Android loses users in the middle of onboarding

- **Evidence:** 57.1% of Android users who start onboarding finish it, against 79.2% on iOS and 75.5% on Web. The share who *start* is the same on all three (about 90%), so the problem sits inside the flow.
- **Implication:** Android is the largest platform (20,965 signups). At the iOS completion rate, about 4,170 more Android users would have finished onboarding.
- **Action:** Log each onboarding screen on Android, find the screen where users leave, and fix that first.

![Funnel by platform](images/funnel_by_platform.png)

### 2. Most users are gone after the first week

- **Evidence:** Only 27.7% of users are active in week 1. The curve then flattens: 18.4% in week 4 and 13.1% in week 12. DAU/MAU averages 5.8% in the last week of the year.
- **Implication:** The first days decide most of the outcome. Work aimed at month 2 or 3 reaches few people.
- **Action:** Put retention work into the first week: a shorter path to the first feature and a reminder on days 1 to 3.

### 3. Referral users stay, paid social users leave

- **Evidence:** Week-4 retention is 25.7% for referral, 19.7% for organic, 18.1% for search and 14.4% for paid social. Referral users also upgrade more often (9.0% of signups, against 4.6% for paid social).
- **Implication:** Cost per signup flatters paid social. Referral is the smallest channel (5,992 signups) and the best one.
- **Action:** Judge channels on cost per retained user, and test a stronger invite prompt.

![Retention by channel](images/retention_by_channel.png)

### 4. Early feature B use goes with much higher retention

- **Evidence:** Among onboarded users, week-4 retention is 33.7% for those who used feature B within 3 days and 19.8% for those who did not, a ratio of 1.70. The same ratio is 1.22 for feature A and 1.21 for feature C. Only 29.1% of onboarded users try feature B within 7 days.
- **Implication:** Feature B is the best candidate for an activation goal.
- **Action:** Run the experiment below before redesigning anything around it.

![Week-4 retention by early feature use](images/feature_retention.png)

### 5. One signup week went badly wrong

- **Evidence:** The cohort of 2025-06-16 (946 users) has 6.8% week-4 retention against an average of 18.4%, which is 5.6 standard deviations below. No other cohort is flagged; the next lowest is 1.2 below. All of its signups were on app version 6.1.
- **Implication:** A bad release costs a whole cohort, and this one was still low in week 12 (3.7%).
- **Action:** Alert on week-1 retention by app version, and roll releases out in stages.

![Week-4 retention by cohort](images/cohort_anomaly.png)

The full cohort heatmap is in [images/retention_heatmap.png](images/retention_heatmap.png).

## Dashboard

`dashboard.py` runs all five SQL files on the users you pick in the sidebar (platform, channel, signup dates). It opens with the headline finding and the biggest fix, recalculated for the filters. One blue is used throughout and orange marks only the problem spots; the theme is set in `.streamlit/config.toml`.

![Dashboard overview](images/dashboard.png)

| Tab | What it shows |
| --- | --- |
| Overview | Headline finding and biggest fix, KPI cards with trend lines (signups, MAU, DAU/MAU, onboarding, week-1 and week-4 retention), active users and stickiness over time |
| Funnel | Signup-to-upgrade funnel, step conversion by platform or channel, full table |
| Retention heatmap | Weekly cohort heatmap with the flagged cohort marked, retention curves by channel or platform |
| Feature adoption | Retention ratio per feature, adoption within 7 and 30 days, week-4 retention of early users vs others |
| Insights | Finding cards with evidence and a recommended action, recalculated for the filters, plus time to first feature use |

## Correlation is not causation

Users who try feature B early may simply be keener, and keen users stay anyway. Comparing only onboarded users removes one such difference but not the rest. Features A and C show it: neither has any planted effect, yet their early users also retain better.

**Suggested experiment:** randomly give half of new users a prompt to try feature B at the end of onboarding, and compare week-4 retention between the *assigned* groups, whether or not people followed the prompt. Randomising removes the keenness problem.

## Tech stack

Python, DuckDB (SQL), pandas and NumPy, Streamlit, Plotly, Matplotlib (static charts).

| File | Purpose |
| --- | --- |
| `generate_data.py` | Builds `app.duckdb`, checks its integrity, saves the README charts |
| `sql/stickiness.sql` | DAU, WAU, MAU and DAU/MAU |
| `sql/funnel.sql` | Signup to upgrade, by platform and channel |
| `sql/retention.sql` | Weekly cohort retention, weeks 0 to 12 |
| `sql/feature_adoption.sql` | Feature adoption, and retention of adopters and others |
| `sql/activation.sql` | Time to first feature use, and unusual cohorts |
| `dashboard.py` | Dashboard that runs the SQL files on the filtered users |
| `.streamlit/config.toml` | Dashboard theme (colours) |

## How to run

Python 3.11 or newer, from the project folder.

Windows:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe generate_data.py --charts
.venv\Scripts\python.exe -m streamlit run dashboard.py
```

macOS / Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python generate_data.py --charts
.venv/bin/python -m streamlit run dashboard.py
```

The dashboard opens at http://localhost:8501 and builds the database itself if `app.duckdb` is missing. Close the dashboard before regenerating the data, because Windows locks the open file.

## SQL skills demonstrated

- Multi-step CTEs, including a strict, time-ordered funnel
- Window functions: `lag`, `first_value`, `row_number`, `rank`, moving averages with a named window
- `QUALIFY`, `GROUPING SETS`, `FILTER` and conditional aggregation
- Rolling distinct counts (WAU and MAU) with a range join on a calendar
- Cohort analysis that leaves out weeks a cohort has not lived through yet
- Percentiles and z-score anomaly detection

## Assumptions and limitations

- The data is synthetic, so effect sizes are my choices and are cleaner than real ones.
- Active means at least one session. Week 0 is 100% by definition because signup opens a session.
- Recent signups have had less time to upgrade, so the upgrade step is understated for them.
- `plan` is the plan at the end of 2025. Cancelling ends the premium plan, not app use.
- The first and last signup weeks are partial.
- The standard deviation used for flagging includes the bad cohort itself, which makes the rule slightly conservative.
- Dashboard filters choose users by signup date and then use their full history.

## Next steps

- Break the onboarding step down by screen.
- Add acquisition cost to compare channels on cost per retained user.
- Fit a survival model that handles users who have not churned yet.
- Add dashboard screenshots to this README.

## Deploy to Streamlit Community Cloud

1. Push this folder to a public GitHub repository.
2. Sign in at https://share.streamlit.io with GitHub and choose **Create app**.
3. Select the repository and branch, and set the main file path to `dashboard.py`.
4. Under advanced settings, choose a Python version that matches the one used here (3.13).
5. Deploy. The first start builds the database, so it takes a little longer.
