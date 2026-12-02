# ARA - Intelligent Personal Finance and Subscription Management Platform

Full-stack Flask + SQLite web application for tracking expenses, recurring subscriptions, monthly budgets, unusual spending detection, budget-exceeded alerts, and personal finance analytics.

## Features Implemented

1. **User Registration & Financial Profiles** (`/api/register`, `/api/login`, `/api/logout`, `/api/profile`)
2. **Manual & CSV Transaction Upload** (`/api/transactions`, `/api/transactions/upload`, `/api/transactions/sample-csv`)
3. **Auto-Categorization** (`Food`, `Travel`, `Shopping`, `Utilities`, `Entertainment`, `Other` via `/api/categorize`)
4. **Recurring Subscription Tracking & Auto-Detection** (`/api/subscriptions`, `/api/subscriptions/detect`)
5. **Monthly Expenditure Summaries & Trends** (`/api/summaries/monthly`)
6. **Budget Limits vs Actual Comparison** (Overall & per-category via `/api/budgets`)
7. **Unusual Spending Pattern Detection** (Outliers, category spikes, duplicate charges, daily spikes via `/api/anomalies`)
8. **Budget Exceeded & Warning Alerts** (`/api/alerts`, `/api/alerts/<id>/read`, `/api/alerts/read-all`)
9. **Subscription Savings Recommendations** (`/api/subscriptions/recommendations`)
10. **Personal Finance Analytics Dashboard** (`/api/dashboard`, SVG Donut / Bar / Trend charts in `templates/index.html`)

## Run Locally

```bash
cd c:\projects\ARA_OFFLINE
python app.py
```

Open `http://127.0.0.1:5000` in your browser. Register an account (or click **Load Demo Data** after signing in) to explore all charts, alerts, anomaly insights, and subscription recommendations.

## Run Automated Test Cases (1-10)

```bash
cd c:\projects\ARA_OFFLINE
python -m unittest discover -s tests -v
```

Or with `pytest`:

```bash
pytest -v
```
