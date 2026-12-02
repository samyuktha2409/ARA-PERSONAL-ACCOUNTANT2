"""Application-based test suite covering Requirements 1-10 for ARA Platform."""

import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import _initialized_dbs, app, init_db
from finance_engine import categorize_description


class AraPlatformTestCase(unittest.TestCase):
    """End-to-end tests for Team 16 Personal Finance & Subscription Management Platform."""

    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        _initialized_dbs.discard(self.db_path)
        app.config["TESTING"] = True
        app.config["DATABASE"] = self.db_path
        init_db(self.db_path)
        self.client = app.test_client()

    def tearDown(self):
        _initialized_dbs.discard(self.db_path)
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def _register_and_login(self, username="alex", email="alex@example.com"):
        res = self.client.post(
            "/api/register",
            json={
                "username": username,
                "email": email,
                "password": "secret123",
                "full_name": "Alex Kumar",
                "monthly_income": 60000,
                "savings_goal": 15000,
            },
        )
        self.assertEqual(res.status_code, 201)
        return res.get_json()["user"]

    # 1. Register users and manage financial profiles
    def test_01_user_registration_login_and_profile_management(self):
        user = self._register_and_login()
        self.assertEqual(user["username"], "alex")
        self.assertEqual(user["monthly_income"], 60000.0)

        # Duplicate registration rejected
        dup = self.client.post(
            "/api/register",
            json={"username": "alex", "email": "other@example.com", "password": "secret123"},
        )
        self.assertEqual(dup.status_code, 409)

        # Update financial profile
        upd = self.client.put(
            "/api/profile",
            json={
                "full_name": "Alex K.",
                "monthly_income": 75000,
                "savings_goal": 20000,
                "currency": "₹",
            },
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.get_json()["user"]["monthly_income"], 75000.0)
        self.assertEqual(upd.get_json()["user"]["savings_goal"], 20000.0)

        # Logout and re-login
        self.assertEqual(self.client.post("/api/logout").status_code, 200)
        self.assertEqual(self.client.get("/api/transactions").status_code, 401)
        login_res = self.client.post(
            "/api/login",
            json={"username": "alex", "password": "secret123"},
        )
        self.assertEqual(login_res.status_code, 200)

    # 2. Allow users to upload or enter transaction records
    def test_02_manual_entry_and_csv_transaction_upload(self):
        self._register_and_login()

        # Manual transaction
        manual = self.client.post(
            "/api/transactions",
            json={
                "amount": 350,
                "description": "Swiggy lunch biryani",
                "category": "Auto",
                "date": "2026-11-05",
                "payment_method": "UPI",
            },
        )
        self.assertEqual(manual.status_code, 201)
        tx = manual.get_json()["transaction"]
        self.assertEqual(tx["category"], "Food")

        # CSV file upload
        csv_content = (
            "date,description,amount,category,payment_method,is_recurring\n"
            "2026-11-06,Uber airport cab,620,,UPI,0\n"
            "2026-11-07,BESCOM Electricity Bill,1450,,NetBanking,1\n"
            "2026-11-08,Netflix Monthly Subscription,649,,Card,1\n"
        )
        upload = self.client.post(
            "/api/transactions/upload",
            data={"file": (io.BytesIO(csv_content.encode("utf-8")), "tx.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(upload.status_code, 201)
        self.assertEqual(upload.get_json()["inserted"], 3)

        listed = self.client.get("/api/transactions?month=2026-11").get_json()
        self.assertEqual(listed["count"], 4)

    # 3. Categorize transactions into food, travel, shopping, utilities and entertainment
    def test_03_transaction_categorization_all_five_categories(self):
        cases = [
            ("Zomato dinner pizza", "Food"),
            ("Metro train ticket", "Travel"),
            ("Amazon clothes shopping", "Shopping"),
            ("BESCOM electricity and wifi broadband bill", "Utilities"),
            ("PVR cinema movie tickets and Netflix", "Entertainment"),
        ]
        for desc, expected in cases:
            result = categorize_description(desc)
            self.assertEqual(result["category"], expected, f"Failed for: {desc}")

        api_res = self.client.post("/api/categorize", json={"description": "JioFiber broadband bill"})
        self.assertEqual(api_res.status_code, 200)
        self.assertEqual(api_res.get_json()["category"], "Utilities")

    # 4. Track recurring subscriptions (manual + auto-detection)
    def test_04_track_and_auto_detect_recurring_subscriptions(self):
        self._register_and_login()

        # Manual subscription
        sub_res = self.client.post(
            "/api/subscriptions",
            json={
                "name": "Gym Membership",
                "amount": 1500,
                "billing_cycle": "monthly",
                "category": "Other",
                "usage_frequency": "medium",
            },
        )
        self.assertEqual(sub_res.status_code, 201)

        # Two monthly recurring transactions for Netflix
        for dt in ("2026-10-06", "2026-11-06"):
            self.client.post(
                "/api/transactions",
                json={"amount": 649, "description": "Netflix Monthly Plan", "date": dt, "is_recurring": True},
            )

        detect = self.client.post("/api/subscriptions/detect", json={"auto_add": True})
        self.assertEqual(detect.status_code, 200)
        self.assertGreaterEqual(detect.get_json()["added_count"], 1)

        subs = self.client.get("/api/subscriptions").get_json()
        names = [s["name"] for s in subs["subscriptions"]]
        self.assertIn("Gym Membership", names)
        self.assertIn("Netflix", names)

    # 5. Generate monthly expenditure summaries
    def test_05_monthly_expenditure_summary(self):
        self._register_and_login()
        self.client.post("/api/transactions", json={"amount": 1000, "description": "Groceries", "category": "Food", "date": "2026-10-10"})
        self.client.post("/api/transactions", json={"amount": 1500, "description": "Groceries", "category": "Food", "date": "2026-11-05"})
        self.client.post("/api/transactions", json={"amount": 500, "description": "Uber ride", "category": "Travel", "date": "2026-11-08", "is_recurring": False})

        res = self.client.get("/api/summaries/monthly?month=2026-11")
        self.assertEqual(res.status_code, 200)
        summary = res.get_json()
        self.assertEqual(summary["total_spent"], 2000.0)
        self.assertEqual(summary["previous_month_spent"], 1000.0)
        self.assertEqual(summary["mom_change"], 1000.0)
        self.assertEqual(summary["transaction_count"], 2)

    # 6. Compare actual expenses against budget limits
    def test_06_compare_actual_expenses_against_budgets(self):
        self._register_and_login()
        self.client.post(
            "/api/budgets",
            json={"budgets": {"ALL": 5000, "Food": 1000, "Travel": 2000}, "month": "ALL"},
        )
        self.client.post("/api/transactions", json={"amount": 1300, "description": "Team dinner", "category": "Food", "date": "2026-11-04"})
        self.client.post("/api/transactions", json={"amount": 800, "description": "Train ticket", "category": "Travel", "date": "2026-11-05"})

        res = self.client.get("/api/budgets?month=2026-11")
        self.assertEqual(res.status_code, 200)
        comp = res.get_json()["comparison"]
        self.assertEqual(comp["overall"]["actual"], 2100.0)
        self.assertEqual(comp["overall"]["status"], "under_budget")

        food = next(c for c in comp["categories"] if c["category"] == "Food")
        self.assertEqual(food["limit"], 1000.0)
        self.assertEqual(food["actual"], 1300.0)
        self.assertEqual(food["status"], "exceeded")

    # 7. Detect unusual spending patterns
    def test_07_detect_unusual_spending_patterns(self):
        self._register_and_login()
        # Normal Food transactions + spike outlier + duplicate charge
        self.client.post("/api/transactions", json={"amount": 200, "description": "Lunch", "category": "Food", "date": "2026-11-01"})
        self.client.post("/api/transactions", json={"amount": 220, "description": "Lunch", "category": "Food", "date": "2026-11-02"})
        self.client.post("/api/transactions", json={"amount": 210, "description": "Dinner", "category": "Food", "date": "2026-11-03"})
        self.client.post("/api/transactions", json={"amount": 4500, "description": "Luxury Banquet", "category": "Food", "date": "2026-11-10"})
        # Duplicate charge within 48h
        self.client.post("/api/transactions", json={"amount": 799, "description": "Duplicate Cafe", "category": "Food", "date": "2026-11-12 10:00:00"})
        self.client.post("/api/transactions", json={"amount": 799, "description": "Duplicate Cafe", "category": "Food", "date": "2026-11-12 12:00:00"})

        res = self.client.get("/api/anomalies?month=2026-11")
        self.assertEqual(res.status_code, 200)
        anomalies = res.get_json()["anomalies"]
        types = {a["type"] for a in anomalies}
        self.assertIn("outlier_transaction", types)
        self.assertIn("duplicate_charge", types)

    # 8. Generate alerts when budgets are exceeded
    def test_08_generate_budget_exceeded_alerts(self):
        self._register_and_login()
        self.client.post("/api/budgets", json={"category": "Shopping", "amount": 1500, "month": "ALL"})
        self.client.post("/api/transactions", json={"amount": 2200, "description": "Amazon jacket", "category": "Shopping", "date": "2026-11-09"})

        alerts_res = self.client.get("/api/alerts?month=2026-11")
        self.assertEqual(alerts_res.status_code, 200)
        data = alerts_res.get_json()
        self.assertGreaterEqual(data["unread_count"], 1)
        exceeded = [a for a in data["alerts"] if a["alert_type"] == "budget_exceeded" and a["category"] == "Shopping"]
        self.assertEqual(len(exceeded), 1)

        # Mark alert read
        alert_id = exceeded[0]["id"]
        self.assertEqual(self.client.post(f"/api/alerts/{alert_id}/read").status_code, 200)

    # 9. Recommend potential subscription savings
    def test_09_recommend_potential_subscription_savings(self):
        self._register_and_login()
        self.client.post(
            "/api/subscriptions",
            json={
                "name": "Disney+ Hotstar",
                "amount": 299,
                "billing_cycle": "monthly",
                "category": "Entertainment",
                "usage_frequency": "unused",
            },
        )
        self.client.post(
            "/api/subscriptions",
            json={
                "name": "Netflix",
                "amount": 649,
                "billing_cycle": "monthly",
                "category": "Entertainment",
                "usage_frequency": "high",
            },
        )

        rec_res = self.client.get("/api/subscriptions/recommendations?month=2026-11")
        self.assertEqual(rec_res.status_code, 200)
        data = rec_res.get_json()
        self.assertGreaterEqual(data["potential_monthly_savings"], 299.0)
        self.assertGreater(len(data["recommendations"]), 0)

    # 10. Display personal finance analytics through dashboards
    def test_10_dashboard_analytics_and_ui_rendering(self):
        self._register_and_login()
        seed_res = self.client.post("/api/demo-seed")
        self.assertEqual(seed_res.status_code, 200)

        dash_res = self.client.get("/api/dashboard")
        self.assertEqual(dash_res.status_code, 200)
        dash = dash_res.get_json()
        for key in ("user", "summary", "budget_comparison", "anomalies", "alerts", "subscriptions", "subscription_savings", "prediction"):
            self.assertIn(key, dash)

        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"ARA Finance", page.data)


if __name__ == "__main__":
    unittest.main()
