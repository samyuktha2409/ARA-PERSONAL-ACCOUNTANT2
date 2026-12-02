# Team 16 — Intelligent Personal Finance and Subscription Management Platform (ARA Finance)

## 1. Team Details

### Team Members
| S.No | Name | Roll Number |
| :--- | :--- | :--- |
| 1 | SAMYUKTHA M | 2024510006 |
| 2 | KIRTHIKA S | 2024510030 |
| 3 | ANUPRIYA V | 2024510043 |
| 4 | YENUGULA PUSHPANJALI | 2024510007 |
| 5 | VISHALI B. J | 2024510013 |

### Submitted By
- **Name:** SAMYUKTHA M
- **Roll Number:** 2024510006

---

## 2. GitHub Link for the Project
- **Repository URL:** https://github.com/samyuktha2409/ARA-PERSONAL-ACCOUNTANT2

---

## 3. Aim
To design and develop an **Intelligent Personal Finance and Subscription Management Platform (ARA Finance)** that empowers individuals to register and manage their financial profiles, record or bulk-upload transactions, automatically categorize expenses (`Food`, `Travel`, `Shopping`, `Utilities`, `Entertainment`, `Other`), track recurring subscriptions, generate monthly expenditure summaries, compare actual spending against overall and category budget limits, detect unusual spending patterns, trigger automated budget-exceeded alerts, recommend actionable subscription savings, and visualize personal finance analytics through an interactive dashboard.

---

## 4. Tools and Technologies Used

| Layer | Tools / Technologies | Purpose |
| :--- | :--- | :--- |
| **Backend Framework** | Python, Flask, Werkzeug (`werkzeug.security`) | RESTful API routing, session-based authentication, and password hashing |
| **Database** | SQLite (`sqlite3`) | Local relational persistence for `users`, `expenses`, `budgets`, `subscriptions`, and `alerts` |
| **Analytics Engine** | Python Standard Library (`statistics`, `datetime`, `collections`, `re`, `csv`, `io`) | Categorization, anomaly detection, recurring cadence detection, budget variance, and savings analysis |
| **Frontend UI** | HTML5, CSS3 (Midnight Emerald & Light themes), Vanilla JavaScript (`fetch` API), Inline SVG Charts | Responsive tabbed analytics dashboard, Donut / Grouped Bar / 6-Month Trend charts, and CSV upload UI |
| **Offline / PWA** | Web App Manifest (`manifest.json`), Service Worker (`service-worker.js`) | Installable web app shell and static asset caching |
| **Testing & DevOps** | Python `unittest` (compatible with `pytest`), Flask `test_client()` | Automated application-based test suite covering Requirements / Test Cases 1–10 |

---

## 5. System Architecture

```mermaid
flowchart TD
    UI["Browser UI (templates/index.html, static/app.js, static/app.css)"] -->|"REST JSON & FormData"| API["Flask Backend (app.py)"]
    API -->|"Auth & Session"| AUTH["Users & Financial Profiles"]
    API -->|"Analytics Calls"| ENGINE["Analytics Engine (finance_engine.py)"]
    ENGINE -->|"Categorize / Summarize / Anomalies / Savings"| API
    API -->|"SQL Queries"| DB[("SQLite Database (expenses.db)")]
    TESTS["Automated Test Suite (tests/test_app.py)"] -->|"Flask test_client()"| API
```

---

## 6. Modules

The platform is organized into 10 functional and DevOps test-case modules implemented across `app.py`, `finance_engine.py`, `templates/index.html`, `static/app.js`, and `tests/test_app.py`:

### Module 1: User Registration & Financial Profile Management
- **Database Table:** `users` (`id`, `username`, `email`, `password_hash`, `full_name`, `monthly_income`, `savings_goal`, `currency`, `created_at`).
- **API Endpoints:** `POST /api/register`, `POST /api/login`, `POST /api/logout`, `GET /api/me`, `PUT /api/profile`.
- **Functionality:** Validates unique usernames/emails, hashes passwords with `generate_password_hash` and verifies with `check_password_hash`, maintains user sessions via Flask `session`, scopes all financial data per `user_id` using the `@login_required` decorator, and lets users update monthly income, savings goals, and preferred currency symbol (`₹`, `$`, `€`, `£`).

### Module 2: Transaction Entry & Bulk CSV Upload
- **Database Table:** `expenses` (`id`, `user_id`, `amount`, `category`, `description`, `merchant`, `payment_method`, `date`, `is_recurring`, `source`, `created_at`) with automatic schema migration for legacy databases inside `init_db()`.
- **API Endpoints:** `GET /api/transactions`, `POST /api/transactions`, `PUT /api/transactions/<id>`, `DELETE /api/transactions/<id>`, `POST /api/transactions/upload`, `GET /api/transactions/sample-csv`.
- **Functionality:** Supports manual entry (amount, date, description/merchant, category, payment method, recurring flag), search and month/category filtering, inline editing/deletion, and multipart CSV upload (`csv.DictReader`) with a downloadable sample CSV template.

### Module 3: Intelligent Transaction Categorization
- **Engine Function:** `categorize_description(description)` and `normalize_category(category)` in `finance_engine.py`.
- **API Endpoint:** `POST /api/categorize` (and `/categorize`).
- **Functionality:** Classifies transaction descriptions into the five core categories — **Food**, **Travel**, **Shopping**, **Utilities**, and **Entertainment** (with `Other` as fallback) — using keyword and multi-word phrase scoring with confidence percentages. Automatically categorizes manual entries set to `Auto` and CSV rows with blank categories.

### Module 4: Recurring Subscription Tracking & Auto-Detection
- **Database Table:** `subscriptions` (`id`, `user_id`, `name`, `amount`, `billing_cycle`, `category`, `next_billing_date`, `last_used_date`, `usage_frequency`, `status`, `auto_detected`, `created_at`).
- **API Endpoints:** `GET /api/subscriptions`, `POST /api/subscriptions`, `PUT /api/subscriptions/<id>`, `DELETE /api/subscriptions/<id>`, `POST /api/subscriptions/detect`.
- **Functionality:** Tracks active, paused, and cancelled subscriptions across `weekly`, `monthly`, `quarterly`, and `yearly` billing cycles (normalizing costs to monthly and annual equivalents). `detect_recurring_transactions()` scans transaction history for known subscription merchants (`Netflix`, `Spotify`, `Disney+ Hotstar`, `JioFiber`, `Amazon Prime`, etc.) and consistent-amount periodic intervals (weekly 5–9 days, monthly 24–36 days, yearly 350–380 days).

### Module 5: Monthly Expenditure Summary Generation
- **Engine Function:** `build_monthly_summary(transactions, subscriptions, month)` in `finance_engine.py`.
- **API Endpoint:** `GET /api/summaries/monthly?month=YYYY-MM`.
- **Functionality:** Computes monthly total expenditure, transaction count, average transaction value, highest transaction, recurring vs. one-time spend split, category-wise breakdown with percentages, month-over-month (MoM) amount and percentage change, daily spending series, and a 6-month expenditure trend.

### Module 6: Budget Limits vs. Actual Expenses Comparison
- **Database Table:** `budgets` (`id`, `user_id`, `category`, `amount`, `month`, `updated_at`, unique on `(user_id, category, month)`).
- **Engine Function:** `compare_budgets(budgets, transactions, month)` in `finance_engine.py`.
- **API Endpoints:** `GET /api/budgets`, `POST /api/budgets`, `DELETE /api/budgets/<category>`.
- **Functionality:** Supports both an overall monthly budget (`ALL`) and per-category limits (`Food`, `Travel`, `Shopping`, `Utilities`, `Entertainment`). Compares actual spend against limits to calculate remaining balance, variance, utilization percentage, and status (`under_budget`, `near_limit` at >=80%, `exceeded` >100%).

### Module 7: Unusual Spending Pattern Detection
- **Engine Function:** `detect_anomalies(transactions, target_month)` in `finance_engine.py`.
- **API Endpoint:** `GET /api/anomalies?month=YYYY-MM`.
- **Functionality:** Identifies four types of spending anomalies with `high`, `medium`, and `low` severity:
  1. **Outlier Transactions:** Transactions exceeding `max(mean + 2 * std_dev, mean * 2.2)` within their category (or overall baseline).
  2. **Category Spending Surges:** Monthly category spending >=150% of the user's prior monthly average (with >=₹300 increase).
  3. **Duplicate / Rapid Repeat Charges:** Identical merchant/description and amount charged twice within 48 hours.
  4. **High-Spend Days:** Daily total spend >=2.5x the user's daily average for the month.

### Module 8: Budget-Exceeded & Anomaly Alerts
- **Database Table:** `alerts` (`id`, `user_id`, `alert_type`, `category`, `severity`, `title`, `message`, `month`, `is_read`, `created_at`).
- **Engine Function:** `evaluate_budget_alerts()` and `_evaluate_transaction_anomaly_alert()` in `app.py`.
- **API Endpoints:** `GET /api/alerts`, `POST /api/alerts/<id>/read`, `POST /api/alerts/read-all`.
- **Functionality:** Automatically creates or updates `budget_exceeded` (`danger`) and `budget_warning` (`warning`) alerts whenever transactions are added, edited, or uploaded via CSV, or when budgets are updated. Displays a live top alert banner, unread badge count, and an Alerts Center with read acknowledgment.

### Module 9: Potential Subscription Savings Recommendations
- **Engine Function:** `analyze_subscription_savings(subscriptions, monthly_income, monthly_budget, transactions)` in `finance_engine.py`.
- **API Endpoint:** `GET /api/subscriptions/recommendations`.
- **Functionality:** Quantifies potential monthly and annual savings by flagging:
  - `unused` subscriptions or subscriptions not used in >=45 days (`Cancel Unused Subscription`).
  - `low`-usage subscriptions (`Pause or Downgrade Low-Usage Plan`).
  - Overlapping subscriptions in the same category such as multiple `Entertainment` services (`Rotate Subscriptions`).
  - High fixed recurring overhead exceeding 20% of budget/income cap.
  - High-usage monthly plans eligible for ~15% annual billing discounts, plus untracked recurring transactions.

### Module 10: Personal Finance Analytics Dashboard & Automated Test Suite
- **API Endpoints:** `GET /api/dashboard`, `GET /api/prediction`, `POST /api/afford`, `POST /api/demo-seed`, `GET /`.
- **Frontend Views:** Tabbed **Midnight Emerald / Light** fintech dashboard (`Analytics Dashboard`, `Transactions`, `Budgets & Alerts`, `Subscriptions & Savings`, `Financial Profile`) featuring KPI cards, an inline SVG **Category Breakdown Donut Chart**, **Budget vs. Actual Grouped Bar Chart**, **6-Month Expenditure Trend Area Chart**, month-end spend forecast, and a **"Can I Afford It?"** decision checker.
- **DevOps Test Suite:** `tests/test_app.py` (`AraPlatformTestCase`) implements 10 automated end-to-end test cases (`test_01` through `test_10`) using isolated temporary SQLite databases and Flask `test_client()`.

---

## 7. Output Screenshots

### 7.1 User Registration Screen (Module 1)
![User Registration Screen](screenshots/01_register.png)

### 7.2 User Sign In Screen (Module 1)
![User Sign In Screen](screenshots/02_signin.png)

### 7.3 Financial Profile & Preferences (Module 1)
![Financial Profile and Preferences](screenshots/03_financial_profile.png)

### 7.4 Transaction Entry, Auto-Categorization & CSV Upload (Modules 2 & 3)
![Record Transaction and CSV Upload](screenshots/04_transactions_upload.png)

### 7.5 Transaction History Across All 5 Categories & Recurring Tags (Modules 2, 3 & 4)
![Transaction History Table](screenshots/05_transaction_history.png)

### 7.6 Analytics Dashboard — KPIs, Category Donut & Budget vs Actual Bar Chart (Modules 5, 6, 8 & 10)
![Analytics Dashboard Top View](screenshots/06_analytics_dashboard.png)

### 7.7 Budgets & Automated Exceeded Alerts (Modules 6 & 8)
![Budgets and Alerts Tab](screenshots/07_budgets_alerts.png)

### 7.8 Recurring Subscriptions & Potential Savings Recommendations (Modules 4 & 9)
![Subscriptions and Savings Tab](screenshots/08_subscriptions_savings.png)

### 7.9 Remaining Screenshots to Capture for 100% Module Coverage
- **Lower Analytics Dashboard (Modules 5 & 7):** Scroll down on the **Analytics Dashboard** tab to capture the **6-Month Expenditure Trend**, **Monthly Expenditure Summary** card, **Unusual Spending Patterns** (outliers & duplicate charges), and **Spend Forecast / Can I Afford It?**.
- **Automated DevOps Test Suite Output (Test Cases 1–10):** `[Insert screenshot of terminal running python -m unittest discover -s tests -v]`

---

## 8. Conclusion
The **Team 16 — Intelligent Personal Finance and Subscription Management Platform (ARA Finance)** successfully upgrades the initial prototype into a complete, multi-user full-stack personal finance platform. By combining SQLite persistence, automated transaction categorization, CSV bulk import, recurring subscription detection, monthly expenditure summaries, per-category budget comparisons, statistical anomaly detection, real-time budget-exceeded alerts, subscription savings recommendations, and an interactive Midnight Emerald / Light analytics dashboard, the system directly addresses the problem of tracking personal expenses and eliminating unnecessary recurring spending. Furthermore, the dedicated `unittest`-based test suite (`tests/test_app.py`) provides repeatable verification across all 10 application requirements and DevOps laboratory test cases.
