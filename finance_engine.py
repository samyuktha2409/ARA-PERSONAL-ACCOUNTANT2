"""Pure analytics, categorization, anomaly detection, and subscription engine for ARA."""

from collections import defaultdict
from datetime import datetime, timedelta
import math
import re
import statistics

CORE_CATEGORIES = [
    "Food",
    "Travel",
    "Shopping",
    "Utilities",
    "Entertainment",
]
ALL_CATEGORIES = CORE_CATEGORIES + ["Other"]

CATEGORY_KEYWORDS = {
    "Food": [
        "food", "lunch", "dinner", "breakfast", "brunch", "biryani", "rice",
        "dosa", "idli", "parotta", "pizza", "burger", "coffee", "tea", "chai",
        "snack", "snacks", "restaurant", "cafe", "bakery", "canteen", "mess",
        "swiggy", "zomato", "ubereats", "grocery", "groceries", "supermarket",
        "blinkit", "zepto", "instamart", "bigbasket", "dmart", "dominos",
        "kfc", "mcdonalds", "starbucks", "milk", "vegetables", "fruits",
    ],
    "Travel": [
        "bus", "train", "uber", "ola", "rapido", "auto", "taxi", "cab",
        "metro", "petrol", "diesel", "fuel", "gas station", "travel",
        "ticket", "flight", "airline", "indigo", "air india", "irctc",
        "makemytrip", "goibibo", "redbus", "toll", "fastag", "parking",
        "hotel", "commute", "trip", "rail", "airport",
    ],
    "Shopping": [
        "shirt", "dress", "clothes", "clothing", "shoe", "shoes", "sneakers",
        "bag", "backpack", "shopping", "amazon", "flipkart", "myntra", "ajio",
        "meesho", "nykaa", "watch", "jeans", "electronics", "mall", "ikea",
        "purchase", "order", "apparel", "accessories", "furniture", "gadget",
    ],
    "Utilities": [
        "electricity", "electric", "power bill", "bescom", "tneb", "tata power",
        "water bill", "water", "gas bill", "lpg", "cylinder", "indane", "hp gas",
        "internet", "wifi", "broadband", "fiber", "jiofiber", "act fibernet",
        "mobile", "recharge", "jio", "airtel", "vi", "bsnl", "postpaid",
        "prepaid", "bill", "rent", "maintenance", "dth", "tata play",
        "utility", "utilities", "eb bill", "phone bill",
    ],
    "Entertainment": [
        "movie", "cinema", "pvr", "inox", "bookmyshow", "game", "gaming",
        "steam", "playstation", "xbox", "netflix", "spotify", "prime video",
        "amazon prime", "hotstar", "disney", "youtube", "youtube premium",
        "concert", "show", "event", "entertainment", "sonyliv", "zee5",
        "apple music", "jiocinema", "theatre", "bowling", "arcade",
    ],
}

SUBSCRIPTION_HINTS = {
    "netflix": ("Netflix", "Entertainment", "monthly"),
    "spotify": ("Spotify", "Entertainment", "monthly"),
    "youtube": ("YouTube Premium", "Entertainment", "monthly"),
    "hotstar": ("Disney+ Hotstar", "Entertainment", "monthly"),
    "disney": ("Disney+ Hotstar", "Entertainment", "monthly"),
    "prime": ("Amazon Prime", "Entertainment", "monthly"),
    "sonyliv": ("SonyLIV", "Entertainment", "monthly"),
    "zee5": ("ZEE5", "Entertainment", "monthly"),
    "apple music": ("Apple Music", "Entertainment", "monthly"),
    "icloud": ("iCloud+", "Utilities", "monthly"),
    "google one": ("Google One", "Utilities", "monthly"),
    "chatgpt": ("ChatGPT Plus", "Utilities", "monthly"),
    "adobe": ("Adobe Creative Cloud", "Utilities", "monthly"),
    "canva": ("Canva Pro", "Utilities", "monthly"),
    "jiofiber": ("JioFiber Broadband", "Utilities", "monthly"),
    "broadband": ("Broadband Internet", "Utilities", "monthly"),
    "wifi": ("WiFi Internet", "Utilities", "monthly"),
    "airtel": ("Airtel Postpaid/Fiber", "Utilities", "monthly"),
    "gym": ("Gym Membership", "Other", "monthly"),
    "fitness": ("Fitness Membership", "Other", "monthly"),
    "swiggy one": ("Swiggy One", "Food", "monthly"),
    "zomato gold": ("Zomato Gold", "Food", "monthly"),
}


def normalize_category(category: str | None) -> str:
    """Return a canonical category name if valid, otherwise 'Other'."""
    if not category:
        return "Other"
    cleaned = str(category).strip().lower()
    for valid in ALL_CATEGORIES:
        if valid.lower() == cleaned:
            return valid
    return "Other"


def categorize_description(description: str | None) -> dict:
    """Classify a transaction description into Food, Travel, Shopping, Utilities, Entertainment, or Other."""
    text = (description or "").lower().strip()
    if not text:
        return {"category": "Other", "confidence": 0.0, "matched_keywords": []}

    scores = {}
    matched = {}
    for category, keywords in CATEGORY_KEYWORDS.items():
        hits = []
        score = 0
        for kw in keywords:
            if " " in kw:
                if kw in text:
                    hits.append(kw)
                    score += 2
            else:
                if re.search(rf"\b{re.escape(kw)}\b", text) or kw in text:
                    hits.append(kw)
                    score += 1
        scores[category] = score
        matched[category] = hits

    best_category = max(scores, key=scores.get)
    best_score = scores[best_category]

    if best_score == 0:
        return {"category": "Other", "confidence": 0.0, "matched_keywords": []}

    total_score = sum(scores.values())
    confidence = round((best_score / total_score) * 100, 1) if total_score > 0 else 0.0
    return {
        "category": best_category,
        "confidence": confidence,
        "matched_keywords": matched[best_category],
    }


def parse_date(date_str: str | None) -> datetime:
    """Parse common ISO / user date strings safely."""
    if not date_str:
        return datetime.now()
    raw = str(date_str).strip()
    if raw.endswith("Z"):
        raw = raw[:-1]
    formats = (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%Y/%m/%d",
    )
    for fmt in formats:
        try:
            return datetime.strptime(raw[:26], fmt)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(raw)
        return dt.replace(tzinfo=None) if dt.tzinfo is not None else dt
    except ValueError:
        return datetime.now()


def month_key(dt_or_str) -> str:
    """Return YYYY-MM for a datetime or date string."""
    if isinstance(dt_or_str, datetime):
        return dt_or_str.strftime("%Y-%m")
    return parse_date(dt_or_str).strftime("%Y-%m")


def previous_month_key(month: str) -> str:
    """Return the YYYY-MM string preceding the given YYYY-MM month."""
    year, mon = map(int, month.split("-"))
    if mon == 1:
        return f"{year - 1}-12"
    return f"{year}-{mon - 1:02d}"


def subscription_monthly_cost(amount: float, billing_cycle: str) -> float:
    """Normalize a subscription amount to its monthly equivalent."""
    amt = float(amount or 0)
    cycle = (billing_cycle or "monthly").lower()
    if cycle == "yearly" or cycle == "annual":
        return round(amt / 12.0, 2)
    if cycle == "weekly":
        return round(amt * 4.33, 2)
    if cycle == "quarterly":
        return round(amt / 3.0, 2)
    return round(amt, 2)


def build_monthly_summary(transactions: list[dict], subscriptions: list[dict], month: str) -> dict:
    """Generate a monthly expenditure summary with category breakdown and MoM delta."""
    month_txs = [tx for tx in transactions if month_key(tx["date"]) == month]
    prev_month = previous_month_key(month)
    prev_txs = [tx for tx in transactions if month_key(tx["date"]) == prev_month]

    total_spent = round(sum(float(tx["amount"]) for tx in month_txs), 2)
    prev_spent = round(sum(float(tx["amount"]) for tx in prev_txs), 2)
    tx_count = len(month_txs)
    avg_tx = round(total_spent / tx_count, 2) if tx_count > 0 else 0.0
    max_tx = max(month_txs, key=lambda t: float(t["amount"]), default=None)

    cat_totals = defaultdict(float)
    cat_counts = defaultdict(int)
    recurring_tx_spend = 0.0
    daily_totals = defaultdict(float)

    for tx in month_txs:
        amt = float(tx["amount"])
        cat = normalize_category(tx.get("category"))
        cat_totals[cat] += amt
        cat_counts[cat] += 1
        if tx.get("is_recurring"):
            recurring_tx_spend += amt
        day_label = parse_date(tx["date"]).strftime("%Y-%m-%d")
        daily_totals[day_label] += amt

    # Ensure core categories always appear in structured analytics
    categories = []
    seen = set()
    for cat in ALL_CATEGORIES:
        amt = round(cat_totals.get(cat, 0.0), 2)
        if cat == "Other" and amt == 0 and cat_counts.get(cat, 0) == 0:
            continue
        pct = round((amt / total_spent) * 100, 1) if total_spent > 0 else 0.0
        categories.append({
            "name": cat,
            "amount": amt,
            "percentage": pct,
            "count": cat_counts.get(cat, 0),
        })
        seen.add(cat)

    categories.sort(key=lambda item: item["amount"], reverse=True)

    active_subs_monthly = round(
        sum(
            subscription_monthly_cost(sub["amount"], sub.get("billing_cycle", "monthly"))
            for sub in subscriptions
            if (sub.get("status") or "active") == "active"
        ),
        2,
    )

    mom_change = round(total_spent - prev_spent, 2)
    mom_change_pct = (
        round((mom_change / prev_spent) * 100, 1)
        if prev_spent > 0
        else (100.0 if total_spent > 0 else 0.0)
    )

    # 6-month trend ending at target month
    trend_months = []
    cur = month
    for _ in range(6):
        trend_months.append(cur)
        cur = previous_month_key(cur)
    trend_months.reverse()

    monthly_totals = defaultdict(float)
    for tx in transactions:
        monthly_totals[month_key(tx["date"])] += float(tx["amount"])

    monthly_trend = [
        {"month": m, "total": round(monthly_totals.get(m, 0.0), 2)}
        for m in trend_months
    ]

    daily_series = [
        {"date": d, "amount": round(v, 2)}
        for d, v in sorted(daily_totals.items())
    ]

    top_category = categories[0] if categories and categories[0]["amount"] > 0 else None
    if not month_txs:
        insight = f"No transactions recorded for {month}. Add or upload transactions to view insights."
    elif top_category and top_category["percentage"] >= 40:
        insight = (
            f"Your highest spending category in {month} is {top_category['name']} "
            f"({top_category['percentage']}% of total spend). Consider trimming discretionary items here."
        )
    else:
        insight = f"Your spending in {month} is well-balanced across categories."

    return {
        "month": month,
        "previous_month": prev_month,
        "total_spent": total_spent,
        "previous_month_spent": prev_spent,
        "mom_change": mom_change,
        "mom_change_pct": mom_change_pct,
        "transaction_count": tx_count,
        "average_transaction": avg_tx,
        "highest_transaction": {
            "id": max_tx["id"],
            "amount": round(float(max_tx["amount"]), 2),
            "description": max_tx.get("description") or max_tx.get("merchant") or "",
            "category": max_tx.get("category"),
            "date": max_tx.get("date"),
        } if max_tx else None,
        "recurring_transaction_spend": round(recurring_tx_spend, 2),
        "one_time_spend": round(max(total_spent - recurring_tx_spend, 0.0), 2),
        "active_subscriptions_monthly": active_subs_monthly,
        "categories": categories,
        "daily_series": daily_series,
        "monthly_trend": monthly_trend,
        "insight": insight,
    }


def compare_budgets(budgets: list[dict], transactions: list[dict], month: str) -> dict:
    """Compare actual expenses for a month against overall and per-category budget limits."""
    month_txs = [tx for tx in transactions if month_key(tx["date"]) == month]
    actual_by_cat = defaultdict(float)
    total_actual = 0.0

    for tx in month_txs:
        amt = float(tx["amount"])
        cat = normalize_category(tx.get("category"))
        actual_by_cat[cat] += amt
        total_actual += amt

    # Prefer month-specific budget over default ('ALL') budget
    resolved = {}
    for b in budgets:
        cat = b["category"]
        b_month = b.get("month") or "ALL"
        if b_month == month:
            resolved[cat] = float(b["amount"])
        elif b_month == "ALL" and cat not in resolved:
            resolved[cat] = float(b["amount"])

    overall_limit = round(resolved.get("ALL", 0.0), 2)
    total_actual = round(total_actual, 2)

    def _status(actual: float, limit: float) -> str:
        if limit <= 0:
            return "no_limit"
        ratio = actual / limit
        if actual > limit:
            return "exceeded"
        if ratio >= 0.8:
            return "near_limit"
        return "under_budget"

    overall_pct = round((total_actual / overall_limit) * 100, 1) if overall_limit > 0 else 0.0
    overall = {
        "category": "ALL",
        "limit": overall_limit,
        "actual": total_actual,
        "remaining": round(overall_limit - total_actual, 2) if overall_limit > 0 else 0.0,
        "variance": round(total_actual - overall_limit, 2) if overall_limit > 0 else 0.0,
        "utilization_pct": overall_pct,
        "status": _status(total_actual, overall_limit),
    }

    category_comparisons = []
    for cat in ALL_CATEGORIES:
        limit = round(resolved.get(cat, 0.0), 2)
        actual = round(actual_by_cat.get(cat, 0.0), 2)
        if limit == 0 and actual == 0 and cat == "Other":
            continue
        pct = round((actual / limit) * 100, 1) if limit > 0 else 0.0
        category_comparisons.append({
            "category": cat,
            "limit": limit,
            "actual": actual,
            "remaining": round(limit - actual, 2) if limit > 0 else 0.0,
            "variance": round(actual - limit, 2) if limit > 0 else 0.0,
            "utilization_pct": pct,
            "status": _status(actual, limit),
        })

    exceeded_categories = [
        c for c in category_comparisons if c["status"] == "exceeded"
    ]

    return {
        "month": month,
        "overall": overall,
        "categories": category_comparisons,
        "exceeded_count": len(exceeded_categories) + (1 if overall["status"] == "exceeded" else 0),
    }


def detect_anomalies(transactions: list[dict], target_month: str) -> list[dict]:
    """Detect unusual spending patterns: statistical outliers, category spikes, duplicates, and daily spikes."""
    if not transactions:
        return []

    anomalies = []
    month_txs = [tx for tx in transactions if month_key(tx["date"]) == target_month]
    if not month_txs:
        return []

    # 1. Category-level and overall transaction outlier detection
    cat_amounts = defaultdict(list)
    all_amounts = []
    for tx in transactions:
        amt = float(tx["amount"])
        all_amounts.append(amt)
        cat_amounts[normalize_category(tx.get("category"))].append(amt)

    overall_mean = statistics.mean(all_amounts) if all_amounts else 0.0
    overall_std = statistics.pstdev(all_amounts) if len(all_amounts) >= 2 else 0.0

    for tx in month_txs:
        amt = float(tx["amount"])
        cat = normalize_category(tx.get("category"))
        peer_amounts = cat_amounts.get(cat, [])

        if len(peer_amounts) >= 3:
            mean_val = statistics.mean(peer_amounts)
            std_val = statistics.pstdev(peer_amounts)
            threshold = max(mean_val + 2.0 * std_val, mean_val * 2.2)
            baseline = mean_val
        elif len(all_amounts) >= 3:
            threshold = max(overall_mean + 2.0 * overall_std, overall_mean * 2.5)
            baseline = overall_mean
        else:
            continue

        if amt > threshold and amt > baseline * 1.5:
            ratio = round(amt / baseline, 1) if baseline > 0 else 0.0
            anomalies.append({
                "type": "outlier_transaction",
                "severity": "high" if ratio >= 3.0 else "medium",
                "title": f"Unusually High {cat} Transaction",
                "description": (
                    f"'{tx.get('description') or tx.get('merchant') or cat}' of "
                    f"₹{amt:.2f} is {ratio}x your typical ₹{baseline:.2f} spend."
                ),
                "transaction_id": tx.get("id"),
                "category": cat,
                "amount": round(amt, 2),
                "baseline_amount": round(baseline, 2),
                "date": tx.get("date"),
            })

    # 2. Month-over-month category spike detection
    monthly_cat_totals = defaultdict(lambda: defaultdict(float))
    for tx in transactions:
        m = month_key(tx["date"])
        c = normalize_category(tx.get("category"))
        monthly_cat_totals[c][m] += float(tx["amount"])

    for cat, month_map in monthly_cat_totals.items():
        current_amt = month_map.get(target_month, 0.0)
        if current_amt <= 0:
            continue
        prior_vals = [val for m, val in month_map.items() if m < target_month and val > 0]
        if not prior_vals:
            continue
        prior_avg = statistics.mean(prior_vals)
        if prior_avg > 0 and current_amt >= prior_avg * 1.5 and (current_amt - prior_avg) >= 300:
            increase_pct = round(((current_amt - prior_avg) / prior_avg) * 100, 1)
            anomalies.append({
                "type": "category_spike",
                "severity": "high" if increase_pct >= 100 else "medium",
                "title": f"{cat} Spending Surge (+{increase_pct}%)",
                "description": (
                    f"{cat} spending reached ₹{current_amt:.2f} in {target_month}, "
                    f"compared to a prior monthly average of ₹{prior_avg:.2f}."
                ),
                "transaction_id": None,
                "category": cat,
                "amount": round(current_amt, 2),
                "baseline_amount": round(prior_avg, 2),
                "date": target_month,
            })

    # 3. Duplicate / rapid repeat charge detection (within 48 hours, same merchant/desc & amount)
    sorted_month = sorted(month_txs, key=lambda t: parse_date(t["date"]))
    seen_pairs = set()
    for i in range(len(sorted_month)):
        tx_a = sorted_month[i]
        desc_a = (tx_a.get("description") or tx_a.get("merchant") or "").strip().lower()
        if not desc_a:
            continue
        dt_a = parse_date(tx_a["date"])
        amt_a = round(float(tx_a["amount"]), 2)
        for j in range(i + 1, len(sorted_month)):
            tx_b = sorted_month[j]
            desc_b = (tx_b.get("description") or tx_b.get("merchant") or "").strip().lower()
            amt_b = round(float(tx_b["amount"]), 2)
            if desc_a != desc_b or abs(amt_a - amt_b) > 0.01:
                continue
            dt_b = parse_date(tx_b["date"])
            if (dt_b - dt_a) <= timedelta(hours=48):
                pair_key = (desc_a, amt_a, dt_a.strftime("%Y-%m-%d"))
                if pair_key not in seen_pairs:
                    seen_pairs.add(pair_key)
                    anomalies.append({
                        "type": "duplicate_charge",
                        "severity": "medium",
                        "title": "Potential Duplicate Charge",
                        "description": (
                            f"Repeated charge of ₹{amt_a:.2f} for '{tx_a.get('description') or desc_a}' "
                            f"within 48 hours."
                        ),
                        "transaction_id": tx_b.get("id"),
                        "category": normalize_category(tx_b.get("category")),
                        "amount": amt_a,
                        "baseline_amount": amt_a,
                        "date": tx_b.get("date"),
                    })

    # 4. Daily total spike detection
    daily_totals = defaultdict(float)
    for tx in month_txs:
        daily_totals[parse_date(tx["date"]).strftime("%Y-%m-%d")] += float(tx["amount"])
    if len(daily_totals) >= 3:
        daily_avg = statistics.mean(daily_totals.values())
        for day, day_amt in sorted(daily_totals.items()):
            if day_amt >= daily_avg * 2.5 and day_amt > 500:
                anomalies.append({
                    "type": "daily_spike",
                    "severity": "low",
                    "title": f"High Spend Day ({day})",
                    "description": (
                        f"Total spend of ₹{day_amt:.2f} on {day} was "
                        f"{round(day_amt / daily_avg, 1)}x your daily average (₹{daily_avg:.2f})."
                    ),
                    "transaction_id": None,
                    "category": "ALL",
                    "amount": round(day_amt, 2),
                    "baseline_amount": round(daily_avg, 2),
                    "date": day,
                })

    severity_rank = {"high": 0, "medium": 1, "low": 2}
    anomalies.sort(key=lambda a: (severity_rank.get(a["severity"], 3), -a["amount"]))
    return anomalies


def _clean_merchant_key(tx: dict) -> str:
    raw = (tx.get("merchant") or tx.get("description") or "").lower().strip()
    raw = re.sub(r"[^a-z0-9\s]", " ", raw)
    raw = re.sub(r"\b(payment|auto|autopay|renewal|bill|subscription|monthly|charge|upi)\b", " ", raw)
    return re.sub(r"\s+", " ", raw).strip()


def detect_recurring_transactions(transactions: list[dict], existing_subscriptions: list[dict] | None = None) -> list[dict]:
    """Identify recurring subscription candidates from transaction history."""
    existing_names = {
        (sub.get("name") or "").strip().lower()
        for sub in (existing_subscriptions or [])
    }

    groups = defaultdict(list)
    for tx in transactions:
        key = _clean_merchant_key(tx)
        if key:
            groups[key].append(tx)

    candidates = []
    seen_names = set()

    for key, txs in groups.items():
        # Check known subscription hints even on single occurrence
        hinted = None
        for kw, info in SUBSCRIPTION_HINTS.items():
            if kw in key:
                hinted = info
                break

        txs_sorted = sorted(txs, key=lambda t: parse_date(t["date"]))
        amounts = [float(t["amount"]) for t in txs_sorted]
        latest = txs_sorted[-1]

        is_recurring_pattern = False
        cycle = hinted[2] if hinted else "monthly"

        if len(txs_sorted) >= 2:
            avg_amt = statistics.mean(amounts)
            max_diff = max(abs(a - avg_amt) for a in amounts)
            consistent_amount = avg_amt > 0 and (max_diff / avg_amt) <= 0.10
            intervals = [
                (parse_date(txs_sorted[i]["date"]) - parse_date(txs_sorted[i - 1]["date"])).days
                for i in range(1, len(txs_sorted))
            ]
            if consistent_amount and intervals:
                avg_gap = statistics.mean(intervals)
                if 24 <= avg_gap <= 36:
                    is_recurring_pattern = True
                    cycle = "monthly"
                elif 5 <= avg_gap <= 9:
                    is_recurring_pattern = True
                    cycle = "weekly"
                elif 350 <= avg_gap <= 380:
                    is_recurring_pattern = True
                    cycle = "yearly"
                elif hinted:
                    is_recurring_pattern = True

        if not is_recurring_pattern and not hinted and not latest.get("is_recurring"):
            continue

        display_name = hinted[0] if hinted else key.title()
        norm_name = display_name.lower()
        if norm_name in seen_names:
            continue
        seen_names.add(norm_name)

        category = hinted[1] if hinted else normalize_category(latest.get("category"))
        if category == "Other" and hinted is None:
            category = categorize_description(display_name)["category"]

        last_dt = parse_date(latest["date"])
        delta_days = 7 if cycle == "weekly" else (365 if cycle == "yearly" else 30)
        next_dt = last_dt + timedelta(days=delta_days)

        candidates.append({
            "name": display_name,
            "amount": round(amounts[-1], 2),
            "billing_cycle": cycle,
            "category": category,
            "next_billing_date": next_dt.strftime("%Y-%m-%d"),
            "last_used_date": last_dt.strftime("%Y-%m-%d"),
            "occurrences": len(txs_sorted),
            "already_tracked": norm_name in existing_names,
            "confidence": 95 if (len(txs_sorted) >= 2 and is_recurring_pattern) else 80,
        })

    return candidates


def analyze_subscription_savings(
    subscriptions: list[dict],
    monthly_income: float = 0.0,
    monthly_budget: float = 0.0,
    transactions: list[dict] | None = None,
) -> dict:
    """Analyze active subscriptions and recommend concrete monthly & annual savings."""
    active_subs = [s for s in subscriptions if (s.get("status") or "active") == "active"]
    total_monthly = round(
        sum(subscription_monthly_cost(s["amount"], s.get("billing_cycle", "monthly")) for s in active_subs),
        2,
    )
    total_annual = round(total_monthly * 12, 2)

    recommendations = []
    potential_monthly_savings = 0.0
    flagged_ids = set()

    # 1. Unused or low-usage subscriptions
    for sub in active_subs:
        usage = (sub.get("usage_frequency") or "medium").lower()
        m_cost = subscription_monthly_cost(sub["amount"], sub.get("billing_cycle", "monthly"))
        stale_days = None
        if sub.get("last_used_date"):
            stale_days = (datetime.now() - parse_date(sub["last_used_date"])).days

        if usage == "unused" or (stale_days is not None and stale_days >= 45):
            flagged_ids.add(sub.get("id"))
            potential_monthly_savings += m_cost
            recommendations.append({
                "subscription_id": sub.get("id"),
                "subscription_name": sub["name"],
                "type": "cancel_unused",
                "priority": "high",
                "action": "Cancel Unused Subscription",
                "reason": (
                    f"{sub['name']} is marked as unused"
                    + (f" (last used {stale_days} days ago)" if stale_days and stale_days >= 45 else "")
                    + ". Cancelling saves 100% of this recurring cost."
                ),
                "monthly_savings": round(m_cost, 2),
                "annual_savings": round(m_cost * 12, 2),
            })
        elif usage == "low":
            flagged_ids.add(sub.get("id"))
            save_est = round(m_cost, 2)
            potential_monthly_savings += save_est
            recommendations.append({
                "subscription_id": sub.get("id"),
                "subscription_name": sub["name"],
                "type": "pause_low_usage",
                "priority": "medium",
                "action": "Pause or Downgrade Low-Usage Plan",
                "reason": (
                    f"{sub['name']} has low usage. Pausing or switching to a free/lower tier "
                    f"can save up to ₹{save_est:.2f}/month."
                ),
                "monthly_savings": save_est,
                "annual_savings": round(save_est * 12, 2),
            })

    # 2. Overlapping subscriptions in the same category (especially Entertainment)
    by_category = defaultdict(list)
    for sub in active_subs:
        by_category[normalize_category(sub.get("category"))].append(sub)

    for cat, subs_in_cat in by_category.items():
        if len(subs_in_cat) >= 2 and cat in ("Entertainment", "Food", "Shopping"):
            sorted_subs = sorted(
                subs_in_cat,
                key=lambda s: subscription_monthly_cost(s["amount"], s.get("billing_cycle", "monthly")),
            )
            # Recommend rotating or consolidating all except the primary one if not already flagged
            for extra in sorted_subs[:-1]:
                m_cost = subscription_monthly_cost(extra["amount"], extra.get("billing_cycle", "monthly"))
                if extra.get("id") not in flagged_ids:
                    potential_monthly_savings += round(m_cost * 0.5, 2)
                recommendations.append({
                    "subscription_id": extra.get("id"),
                    "subscription_name": extra["name"],
                    "type": "consolidate_overlap",
                    "priority": "medium",
                    "action": f"Rotate {cat} Subscriptions",
                    "reason": (
                        f"You have {len(subs_in_cat)} active {cat} subscriptions "
                        f"({', '.join(s['name'] for s in subs_in_cat)}). Rotating {extra['name']} "
                        f"every other month can save ~₹{m_cost * 0.5:.2f}/month."
                    ),
                    "monthly_savings": round(m_cost * 0.5, 2),
                    "annual_savings": round(m_cost * 6, 2),
                })

    # 3. High subscription burden check relative to income or monthly budget
    reference_cap = monthly_budget if monthly_budget > 0 else (monthly_income * 0.5 if monthly_income > 0 else 0)
    if reference_cap > 0 and total_monthly > reference_cap * 0.20:
        share_pct = round((total_monthly / reference_cap) * 100, 1)
        recommendations.append({
            "subscription_id": None,
            "subscription_name": "Overall Subscription Portfolio",
            "type": "high_burden",
            "priority": "high",
            "action": "Reduce Recurring Fixed Overhead",
            "reason": (
                f"Active subscriptions (₹{total_monthly:.2f}/month) consume {share_pct}% of your "
                f"reference budget/spending cap. Target keeping subscriptions under 15%."
            ),
            "monthly_savings": round(max(total_monthly - reference_cap * 0.15, 0), 2),
            "annual_savings": round(max(total_monthly - reference_cap * 0.15, 0) * 12, 2),
        })

    # 4. Annual billing discount opportunity for high-usage monthly subscriptions
    for sub in active_subs:
        if (sub.get("billing_cycle") or "monthly").lower() == "monthly" and (sub.get("usage_frequency") or "").lower() == "high":
            m_cost = float(sub["amount"])
            est_save = round(m_cost * 0.15, 2)
            recommendations.append({
                "subscription_id": sub.get("id"),
                "subscription_name": sub["name"],
                "type": "annual_switch",
                "priority": "low",
                "action": "Consider Annual Billing Discount",
                "reason": (
                    f"You use {sub['name']} frequently. Switching from monthly to an annual plan "
                    f"typically saves ~15% (about ₹{est_save:.2f}/month)."
                ),
                "monthly_savings": est_save,
                "annual_savings": round(est_save * 12, 2),
            })

    # 5. Unregistered recurring expenses found in transaction history
    untracked = [
        c for c in detect_recurring_transactions(transactions or [], subscriptions)
        if not c["already_tracked"]
    ]

    potential_monthly_savings = round(min(potential_monthly_savings, total_monthly), 2)
    return {
        "active_count": len(active_subs),
        "total_monthly_cost": total_monthly,
        "total_annual_cost": total_annual,
        "potential_monthly_savings": potential_monthly_savings,
        "potential_annual_savings": round(potential_monthly_savings * 12, 2),
        "recommendations": recommendations,
        "untracked_recurring_candidates": untracked,
    }
