"""API tests for the Kiosk backend.

Run with:  python -m pytest backend/tests -v
Uses the FastAPI TestClient against a throwaway SQLite database.
"""

import csv
import io
import os
import sys
import threading
import uuid
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

# Ensure the backend package is importable regardless of CWD.
BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

# Use a temporary DB for every test run.
DB = Path(os.environ.get("KIOSK_TEST_DB", "/tmp/kiosk-test.db")).resolve()
os.environ["DATABASE_PATH"] = str(DB)
# Seed creates the admin account with ADMIN_PASSWORD (or a random password).
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "test-admin-password")
os.environ["ADMIN_PASSWORD"] = ADMIN_PASSWORD
try:
    DB.unlink()
except FileNotFoundError:
    pass


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def products(client):
    r = client.get("/api/products")
    assert r.status_code == 200
    data = r.json()
    assert len(data) > 0, "seed products should exist"
    return data


@pytest.fixture(scope="session")
def admin_headers(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# --------------------------------------------------------------------------- #
# Currency / pricing
# --------------------------------------------------------------------------- #
def test_products_expose_optional_image_url(products):
    for p in products:
        assert "image_url" in p
        assert p["image_url"] is None or p["image_url"].startswith("/api/images/")


def test_products_are_sek_priced(products):
    for p in products:
        assert isinstance(p["price"], (int, float))
        assert p["price"] >= 0


def test_product_barcodes_support_multiple_scans_and_unique_lookup(
    client, admin_headers
):
    created = client.post(
        "/api/products",
        headers=admin_headers,
        json={
            "name": "Barcode Test Drink",
            "price": 2.5,
            "stock": 5,
            "barcodes": [" 00012345 ", "DRINK-A", "drink-a", ""],
        },
    )
    assert created.status_code == 201, created.text
    product = created.json()
    assert product["barcodes"] == ["00012345", "drink-a"]

    for barcode in ("00012345", "DRINK-A"):
        found = client.get(f"/api/products/barcode/{barcode}")
        assert found.status_code == 200
        assert found.json()["id"] == product["id"]

    duplicate = client.post(
        "/api/products",
        headers=admin_headers,
        json={
            "name": "Duplicate Barcode Test",
            "price": 1,
            "stock": 1,
            "barcodes": ["drink-a"],
        },
    )
    assert duplicate.status_code == 409

    updated = client.put(
        f"/api/products/{product['id']}",
        headers=admin_headers,
        json={"barcodes": ["NEW-CODE", "new-code"]},
    )
    assert updated.status_code == 200
    assert updated.json()["barcodes"] == ["new-code"]
    assert client.get("/api/products/barcode/00012345").status_code == 404
    assert client.get("/api/products/barcode/NEW-CODE").json()["id"] == product["id"]

    inactive = client.put(
        f"/api/products/{product['id']}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert inactive.status_code == 200
    assert client.get("/api/products/barcode/new-code").status_code == 404
    assert client.get("/api/products/barcode/not-found").status_code == 404
    assert client.post(
        "/api/products",
        json={"name": "Unauthorized", "price": 1, "stock": 1},
    ).status_code == 401


# --------------------------------------------------------------------------- #
# Customer checkout / tab model
# --------------------------------------------------------------------------- #
def test_checkout_creates_customer(client, products):
    r = client.post(
        "/api/orders",
        json={"customer_username": "alice", "items": [{"product_id": products[0]["id"], "quantity": 2}]},
    )
    assert r.status_code == 201
    order = r.json()
    assert order["status"] == "pending"
    assert order["customer_username"] == "alice"
    # no tax: total == subtotal == unit_price * qty
    assert order["total"] == pytest.approx(order["subtotal"])
    assert order["total"] == pytest.approx(products[0]["price"] * 2)


def test_balance_accumulates_case_insensitive(client, products, admin_headers):
    # alice still has an unpaid order from test_checkout_creates_customer; with
    # the payment due date already passed, a new purchase must be blocked
    # regardless of username casing.
    assert client.put(
        "/api/settings/payment_due_date",
        json={"key": "payment_due_date", "value": "2020-01-01"},
        headers=admin_headers,
    ).status_code == 200
    try:
        r = client.post(
            "/api/orders",
            json={"customer_username": "Alice", "items": [{"product_id": products[1]["id"], "quantity": 1}]},
        )
        assert r.status_code == 403
        assert "unpaid" in r.json()["detail"].lower()
        # no extra order or balance was created
        lookup = client.get("/api/customers/alice").json()
        assert lookup["customer"]["username"] == "alice"  # case-insensitive match
        assert len(lookup["orders"]) == 1
        assert lookup["balance"] == pytest.approx(products[0]["price"] * 2)
    finally:
        client.put(
            "/api/settings/payment_due_date",
            json={"key": "payment_due_date", "value": ""},
            headers=admin_headers,
        )


def test_checkout_requires_username(client, products):
    r = client.post("/api/orders", json={"items": [{"product_id": products[0]["id"], "quantity": 1}]})
    assert r.status_code == 422
    r = client.post(
        "/api/orders",
        json={"customer_username": "   ", "items": [{"product_id": products[0]["id"], "quantity": 1}]},
    )
    assert r.status_code == 400


def test_lookup_unknown_customer_404(client):
    assert client.get("/api/customers/nobody").status_code == 404


def test_customer_suggest_prefix(client):
    """Public autocomplete only returns matching usernames, capped."""
    # Existing customers from earlier tests: 'alice', 'special_tester', 'abuser'
    r = client.get("/api/customers/suggest?q=ali")
    assert r.status_code == 200
    assert "alice" in r.json()
    # case-insensitive
    r = client.get("/api/customers/suggest?q=ALI")
    assert "alice" in r.json()
    # no match -> empty, never leaks balances/history
    r = client.get("/api/customers/suggest?q=zzz")
    assert r.status_code == 200
    assert r.json() == []
    # empty query -> no dump
    assert client.get("/api/customers/suggest?q=").json() == []
    # limit honoured
    r = client.get("/api/customers/suggest?q=a&limit=1")
    assert len(r.json()) == 1


# --------------------------------------------------------------------------- #
# Security hardening
# --------------------------------------------------------------------------- #
def test_forged_token_with_known_secret_rejected(client):
    """A token signed with the old well-known secret must be rejected."""
    import base64
    import hashlib
    import hmac
    import json
    import time

    def b64url(data):
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    secret = "change-me-in-production"  # the historically hardcoded key
    header = b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = b64url(
        json.dumps({"sub": "admin", "exp": int(time.time()) + 3600}).encode()
    )
    msg = f"{header}.{payload}".encode()
    sig = b64url(hmac.new(secret.encode(), msg, hashlib.sha256).digest())
    forged = f"{header}.{payload}.{sig}"

    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401


def test_secret_key_is_not_hardcoded(client):
    from config import settings

    assert settings.secret_key not in ("", "change-me-in-production")
    assert len(settings.secret_key) >= 32


def test_cors_blocks_foreign_origins(client):
    r = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
    assert r.headers.get("access-control-allow-origin") is None
    r = client.get("/api/health", headers={"Origin": "https://localhost"})
    assert r.headers.get("access-control-allow-origin") == "https://localhost"


def test_login_rate_limited_after_failures(client):
    from routers import auth as auth_router

    for _ in range(5):
        r = client.post(
            "/api/auth/login", json={"username": "admin", "password": "wrong"}
        )
        assert r.status_code == 401
    r = client.post(
        "/api/auth/login", json={"username": "admin", "password": "wrong"}
    )
    assert r.status_code == 429
    auth_router._failed_attempts.clear()


def test_rate_limiter_ignores_spoofed_xff(client):
    """The limiter keys on the last X-Forwarded-For hop (set by nginx), so a
    spoofed leading value must not reset the counter."""
    from routers import auth as auth_router

    auth_router._failed_attempts.clear()
    # 5 failures from a fixed real IP (appended last) -> lockout, even though
    # the client spoofs a different leading hop each time.
    for _ in range(5):
        r = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "nope"},
            headers={"X-Forwarded-For": "1.2.3.4, 203.0.113.9"},
        )
        assert r.status_code == 401
    r = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "nope"},
        headers={"X-Forwarded-For": "5.6.7.8, 203.0.113.9"},
    )
    assert r.status_code == 429
    auth_router._failed_attempts.clear()


def test_password_too_short_rejected(client, admin_headers):
    r = client.post(
        "/api/users",
        json={"username": "shortpass", "password": "short"},
        headers=admin_headers,
    )
    assert r.status_code == 422
    # updating a password that is too short is also rejected
    users = client.get("/api/users", headers=admin_headers).json()
    target = next(u for u in users if u["username"] == "admin")
    r = client.put(
        f"/api/users/{target['id']}",
        json={"password": "short"},
        headers=admin_headers,
    )
    assert r.status_code == 422


def test_order_rejects_negative_and_zero_quantity(client, products):
    pid = products[0]["id"]
    stock_before = client.get(f"/api/products/{pid}").json()["stock"]
    r = client.post(
        "/api/orders",
        json={"customer_username": "abuser", "items": [{"product_id": pid, "quantity": -50}]},
    )
    assert r.status_code == 422
    r = client.post(
        "/api/orders",
        json={"customer_username": "abuser", "items": [{"product_id": pid, "quantity": 0}]},
    )
    assert r.status_code == 422
    # stock unchanged and no negative-balance customer was created
    assert client.get(f"/api/products/{pid}").json()["stock"] == stock_before
    assert client.get("/api/customers/abuser").status_code == 404


def test_order_rejects_excess_quantity_items(client, products):
    pid = products[0]["id"]
    items = [{"product_id": pid, "quantity": 1} for _ in range(60)]
    r = client.post(
        "/api/orders",
        json={"customer_username": "bigcart", "items": items},
    )
    assert r.status_code == 422


def test_order_stock_is_not_oversold_under_concurrency(client, admin_headers):
    from fastapi.testclient import TestClient
    from main import app

    pid = client.get("/api/products").json()[0]["id"]
    stock_before = client.get(f"/api/products/{pid}").json()["stock"]
    barrier = threading.Barrier(2)
    usernames = [f"race_user_{uuid.uuid4().hex}", f"race_user_{uuid.uuid4().hex}"]

    def buy_once(username: str):
        barrier.wait()
        with TestClient(app) as c:
            return c.post(
                "/api/orders",
                json={"customer_username": username, "items": [{"product_id": pid, "quantity": 1}]},
            )

    try:
        client.put(
            f"/api/products/{pid}",
            json={"stock": 1},
            headers=admin_headers,
        )
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(buy_once, usernames))

        statuses = [r.status_code for r in results]
        assert statuses.count(201) == 1
        assert statuses.count(400) == 1
        assert client.get(f"/api/products/{pid}").json()["stock"] == 0
        for username in usernames:
            lookup = client.get(f"/api/customers/{username}")
            if lookup.status_code != 200:
                continue
            for order in lookup.json()["orders"]:
                if order["status"] == "pending":
                    r = client.patch(
                        f"/api/orders/{order['id']}/status?new_status=cancelled",
                        headers=admin_headers,
                    )
                    assert r.status_code == 200, r.text
    finally:
        client.put(
            f"/api/products/{pid}",
            json={"stock": stock_before},
            headers=admin_headers,
        )


def test_disabled_user_token_invalid(client, admin_headers):
    # Create a second admin whose token stays valid after the main user is
    # disabled (safe user cannot re-enable itself).
    r = client.post(
        "/api/users",
        json={"username": "backup_admin", "password": "backup-pass"},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    r = client.post(
        "/api/auth/login", json={"username": "backup_admin", "password": "backup-pass"}
    )
    assert r.status_code == 200, r.text
    backup_headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    users = client.get("/api/users", headers=admin_headers).json()
    admin_id = next(u["id"] for u in users if u["username"] == "admin")
    assert client.get("/api/auth/me", headers=admin_headers).status_code == 200

    client.put(f"/api/users/{admin_id}", json={"is_active": False}, headers=backup_headers)
    # The disabled admin's token is now invalid.
    assert client.get("/api/auth/me", headers=admin_headers).status_code == 401
    # Re-enable via the second admin so later tests keep working.
    client.put(f"/api/users/{admin_id}", json={"is_active": True}, headers=backup_headers)
    assert client.get("/api/auth/me", headers=admin_headers).status_code == 200


def test_upload_rejects_spoofed_image(client, admin_headers, products):
    """Declared image/png but actual content is text -> rejected."""
    pid = products[0]["id"]
    r = client.post(
        f"/api/products/{pid}/image",
        headers=admin_headers,
        files={"file": ("x.png", b"<script>alert(1)</script>", "image/png")},
    )
    assert r.status_code in (400, 422)


# --------------------------------------------------------------------------- #
# Customer stats
# --------------------------------------------------------------------------- #
def test_customer_stats(client):
    lookup = client.get("/api/customers/alice").json()
    stats = lookup["stats"]
    assert stats["orders"] == 1
    assert stats["items_bought"] == 2
    assert stats["top_item_qty"] >= 1
    assert stats["total_spent"] == pytest.approx(
        stats["balance"] + stats["total_paid"]
    )
    assert stats["avg_orders_per_month"] >= 1
    assert stats["busiest_day"] in {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"}
    assert len(stats["orders_per_month"]) == 1
    assert stats["orders_per_month"][0]["orders"] == 1
    assert len(stats["orders_by_weekday"]) == 1
    assert stats["next_due_date"] is None  # no due date configured by default


# --------------------------------------------------------------------------- #
# Admin: customers, reports, payment flow
# --------------------------------------------------------------------------- #
def test_admin_list_customers(client, admin_headers):
    r = client.get("/api/customers", headers=admin_headers)
    assert r.status_code == 200
    assert any(c["username"] == "alice" for c in r.json())
    # requires auth
    assert client.get("/api/customers").status_code == 401


def test_admin_auth_required(client):
    assert client.get("/api/reports/summary").status_code == 401


def test_reports_outstanding_before_payment(client, admin_headers):
    summ = client.get("/api/reports/summary?basis=paid", headers=admin_headers).json()
    assert summ["outstanding"] > 0
    assert summ["pending_orders"] >= 1
    assert summ["today"]["revenue"] == 0  # nothing paid yet
    # Sales on credit count by default: today's unpaid purchases are sales.
    sales = client.get("/api/reports/summary", headers=admin_headers).json()
    assert sales["basis"] == "sales"
    assert sales["today"]["revenue"] == pytest.approx(summ["outstanding"])


def test_customer_insights_rank_paid_customers_and_show_latest_payment(
    client, products, admin_headers
):
    product = max(products, key=lambda item: item["stock"])
    created_orders = []
    for username, quantity in (("insight_runner_up", 4), ("insight_leader", 8)):
        response = client.post(
            "/api/orders",
            json={
                "customer_username": username,
                "items": [{"product_id": product["id"], "quantity": quantity}],
            },
        )
        assert response.status_code == 201
        order_id = response.json()["id"]
        paid = client.patch(
            f"/api/orders/{order_id}/status?new_status=paid",
            headers=admin_headers,
        )
        assert paid.status_code == 200
        created_orders.append(paid.json())

    insights = client.get(
        "/api/reports/customer-insights?basis=paid", headers=admin_headers
    ).json()
    for period in ("today", "week", "month"):
        ranked = insights[period]
        assert ranked[0]["username"] == "insight_leader"
        assert ranked[0]["orders"] == 1
        assert ranked[0]["spent"] > next(
            row["spent"] for row in ranked if row["username"] == "insight_runner_up"
        )
    for period in ("products_today", "products_week", "products_month"):
        assert insights[period][0]["product"] == product["name"]
        assert insights[period][0]["quantity"] >= 12

    assert insights["last_paid"]["username"] == "insight_leader"
    assert insights["last_paid"]["order_id"] == created_orders[-1]["id"]
    assert insights["last_paid"]["amount"] == pytest.approx(
        created_orders[-1]["total"]
    )
    stats = client.get("/api/customers/insight_leader").json()["stats"]
    assert stats["paid_orders"] == 1
    assert stats["pending_orders"] == 0
    assert stats["cancelled_orders"] == 0
    assert stats["last_paid_amount"] == pytest.approx(created_orders[-1]["total"])


def test_reset_payment_clears_balance(client, admin_headers):
    r = client.post("/api/customers/alice/reset-payment", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["settled"] == 1
    lookup = client.get("/api/customers/alice").json()
    assert lookup["balance"] == pytest.approx(0)
    assert lookup["total_paid"] > 0


def test_reports_reflect_paid_after_reset(client, admin_headers):
    summ = client.get("/api/reports/summary", headers=admin_headers).json()
    assert summ["outstanding"] == pytest.approx(0)
    assert summ["today"]["revenue"] > 0
    top = client.get("/api/reports/top-products?limit=3", headers=admin_headers).json()
    assert len(top) <= 3


def test_customer_insights_rank_by_payment_date(client, admin_headers):
    from database import SessionLocal
    from models import Order
    from timeutil import utcnow

    settled_late = f"settled_late_{uuid.uuid4().hex[:8]}"
    settled_early = f"settled_early_{uuid.uuid4().hex[:8]}"
    settled_control = f"settled_control_{uuid.uuid4().hex[:8]}"
    ranking_product = client.post(
        "/api/products",
        headers=admin_headers,
        json={
            "name": f"Ranking Test {uuid.uuid4().hex[:8]}",
            "price": 100,
            "stock": 10,
        },
    )
    assert ranking_product.status_code == 201, ranking_product.text
    order_ids = {}
    for username, quantity in (
        (settled_late, 3),
        (settled_early, 3),
        (settled_control, 1),
    ):
        response = client.post(
            "/api/orders",
            json={
                "customer_username": username,
                "items": [
                    {"product_id": ranking_product.json()["id"], "quantity": quantity}
                ],
            },
        )
        assert response.status_code == 201, response.text
        order_id = response.json()["id"]
        paid = client.patch(
            f"/api/orders/{order_id}/status?new_status=paid",
            headers=admin_headers,
        )
        assert paid.status_code == 200, paid.text
        order_ids[username] = order_id

    now = utcnow()
    with SessionLocal() as db:
        late_order = db.get(Order, order_ids[settled_late])
        early_order = db.get(Order, order_ids[settled_early])
        control_order = db.get(Order, order_ids[settled_control])
        late_order.created_at = now - timedelta(days=60)
        late_order.completed_at = now - timedelta(minutes=1)
        early_order.created_at = now
        early_order.completed_at = now - timedelta(days=60)
        control_order.completed_at = now - timedelta(minutes=2)
        db.commit()

    insights = client.get(
        "/api/reports/customer-insights?limit=20&basis=paid", headers=admin_headers
    ).json()
    for period in ("today", "week", "month"):
        usernames = [row["username"] for row in insights[period]]
        assert settled_late in usernames
        assert settled_early not in usernames
        assert usernames.index(settled_late) < usernames.index(settled_control)


def test_customer_self_service_payment_is_admin_enabled(
    client, products, admin_headers
):
    username = f"selfpay_{uuid.uuid4().hex[:8]}"
    order = client.post(
        "/api/orders",
        json={
            "customer_username": username,
            "items": [{"product_id": products[0]["id"], "quantity": 1}],
        },
    )
    assert order.status_code == 201, order.text
    path = f"/api/customers/{username}/self-mark-paid"
    setting_path = "/api/settings/customer_self_service_payment"
    try:
        disabled = client.post(path, json={})
        assert disabled.status_code == 403

        enabled = client.put(
            setting_path,
            headers=admin_headers,
            json={"key": "customer_self_service_payment", "value": "true"},
        )
        assert enabled.status_code == 200, enabled.text
        paid = client.post(path, json={})
        assert paid.status_code == 200, paid.text
        assert paid.json()["settled"] == 1

        history = client.get(f"/api/customers/{username}").json()
        assert history["balance"] == pytest.approx(0)
        assert history["orders"][0]["status"] == "paid"
    finally:
        client.put(
            setting_path,
            headers=admin_headers,
            json={"key": "customer_self_service_payment", "value": "false"},
        )


def test_reports_csv_exports_stock_balances_and_report_statistics(
    client, admin_headers
):
    product_name = '=HYPERLINK("https://example.test"), Item'
    product_response = client.post(
        "/api/products",
        headers=admin_headers,
        json={"name": product_name, "price": 3.25, "stock": 10},
    )
    assert product_response.status_code == 201, product_response.text
    product_id = product_response.json()["id"]

    for status in ("pending", "paid"):
        order_response = client.post(
            "/api/orders",
            json={
                "customer_username": "csv_export_customer",
                "items": [{"product_id": product_id, "quantity": 1}],
            },
        )
        assert order_response.status_code == 201, order_response.text
        if status == "paid":
            paid = client.patch(
                f"/api/orders/{order_response.json()['id']}/status?new_status=paid",
                headers=admin_headers,
            )
            assert paid.status_code == 200

    unauthorized = client.get("/api/reports/export.csv")
    assert unauthorized.status_code == 401

    response = client.get("/api/reports/export.csv", headers=admin_headers)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"].startswith(
        'attachment; filename="kiosk-report-'
    )
    rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))

    customer_rows = [
        row for row in rows
        if row["section"] == "customer_balance"
        and row["name"] == "csv_export_customer"
    ]
    assert len(customer_rows) == 1
    assert customer_rows[0]["count"] == "1"
    assert float(customer_rows[0]["amount"]) == pytest.approx(3.25)

    inventory = next(
        row for row in rows
        if row["section"] == "inventory" and row["id"] == str(product_id)
    )
    assert inventory["name"] == "'" + product_name
    assert inventory["stock"] == "8"
    assert float(inventory["stock_value"]) == pytest.approx(26.0)
    assert any(row["section"] == "sales_summary" for row in rows)
    assert any(row["section"] == "customer_summary" for row in rows)
    assert any(row["section"] == "payment_due_date" for row in rows)
    assert any(
        row["section"] == "top_customers"
        and row["name"] == "csv_export_customer"
        for row in rows
    )
    assert any(
        row["section"] == "last_payment"
        and row["name"] == "csv_export_customer"
        for row in rows
    )


def test_order_items_endpoint(client, admin_headers):
    lookup = client.get("/api/customers/alice").json()
    order_id = lookup["orders"][0]["id"]
    items = client.get(f"/api/orders/{order_id}/items", headers=admin_headers)
    assert items.status_code == 200
    assert len(items.json()) >= 1


def test_mark_order_paid(client, products, admin_headers):
    # create a fresh pending order, then mark it paid
    r = client.post(
        "/api/orders",
        json={"customer_username": "alice", "items": [{"product_id": products[0]["id"], "quantity": 1}]},
    )
    assert r.status_code == 201
    order_id = r.json()["id"]
    paid_before = client.get("/api/customers/alice").json()["total_paid"]
    r = client.patch(
        f"/api/orders/{order_id}/status?new_status=paid", headers=admin_headers
    )
    assert r.status_code == 200
    after = client.get("/api/customers/alice").json()
    assert after["total_paid"] > paid_before
    assert after["balance"] == pytest.approx(0)
    # alice now has 2 orders / 3 items aggregate, and the per-month stats
    # reflect both (same calendar month).
    stats = after["stats"]
    assert stats["orders"] == 2
    assert stats["items_bought"] == 3
    assert stats["orders_per_month"][0]["orders"] == 2
    assert stats["avg_orders_per_month"] == 2.0


# --------------------------------------------------------------------------- #
# Product images
# --------------------------------------------------------------------------- #
def _sample_png() -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"  # signature
        b"\x00\x00\x00\rIHDR"  # chunk header
        + (8).to_bytes(4, "big") + (8).to_bytes(4, "big") + (8).to_bytes(5, "big")
        + b"\x00\x00\x00\x00IDATA"  # start IDAT placeholder
    )


def test_upload_product_image(client, admin_headers, products):
    pid = products[0]["id"]
    r = client.post(
        f"/api/products/{pid}/image",
        headers=admin_headers,
        files={"file": ("test.png", _sample_png(), "image/png")},
    )
    assert r.status_code == 200, r.text
    url = r.json()["image_url"]
    assert url and url.startswith("/api/images/")

    # Image should be fetchable
    img = client.get(url)
    assert img.status_code == 200
    assert img.headers["content-type"] == "image/png"

    # Requires auth
    unauth = client.post(
        f"/api/products/{pid}/image",
        files={"file": ("x.png", _sample_png(), "image/png")},
    )
    assert unauth.status_code in (401, 422)


def test_upload_rejects_bad_type(client, admin_headers, products):
    pid = products[0]["id"]
    r = client.post(
        f"/api/products/{pid}/image",
        headers=admin_headers,
        files={"file": ("x.txt", b"hello", "text/plain")},
    )
    assert r.status_code == 400


def test_delete_product_image(client, admin_headers, products):
    pid = products[0]["id"]
    url = client.get(f"/api/products/{pid}").json()["image_url"]
    # ensure there is an image attached first
    if not url:
        client.post(
            f"/api/products/{pid}/image",
            headers=admin_headers,
            files={"file": ("t.png", _sample_png(), "image/png")},
        )
        url = client.get(f"/api/products/{pid}").json()["image_url"]
        assert url, "image should have been uploaded"
    r = client.delete(f"/api/products/{pid}/image", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["image_url"] is None


# --------------------------------------------------------------------------- #
# Weekly specials
# --------------------------------------------------------------------------- #
def test_product_weekly_special_fields(client, admin_headers, products):
    pid = products[0]["id"]
    r = client.put(
        f"/api/products/{pid}",
        headers=admin_headers,
        json={"is_weekly_special": True, "special_price": 1.5},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["is_weekly_special"] is True
    assert data["special_price"] == pytest.approx(1.5)


def test_order_uses_special_price_for_weekly_special(client, admin_headers, products):
    # Make the first product a weekly special priced below its normal price.
    pid = products[0]["id"]
    normal = products[0]["price"]
    client.put(
        f"/api/products/{pid}",
        headers=admin_headers,
        json={"is_weekly_special": True, "special_price": 1.0},
    )
    r = client.post(
        "/api/orders",
        json={"customer_username": "special_tester", "items": [{"product_id": pid, "quantity": 2}]},
    )
    assert r.status_code == 201
    order = r.json()
    assert order["total"] == pytest.approx(2.0)
    assert order["total"] != pytest.approx(normal * 2)

    # settle the tab through the admin reset flow before the next purchase
    assert client.post(
        "/api/customers/special_tester/reset-payment", headers=admin_headers
    ).status_code == 200

    # Non-special products still use their normal price.
    r2 = client.post(
        "/api/orders",
        json={"customer_username": "special_tester", "items": [{"product_id": products[1]["id"], "quantity": 1}]},
    )
    assert r2.status_code == 201
    assert r2.json()["total"] == pytest.approx(products[1]["price"])


# --------------------------------------------------------------------------- #
# Payment due dates / per-user statistics
# --------------------------------------------------------------------------- #
def _parse_api_dt(value):
    from datetime import datetime

    return datetime.fromisoformat(str(value).replace(" ", "T"))


def test_due_date_absent_by_default(client, products):
    """With no payment due date configured, orders get no due date at all."""
    assert client.get("/api/settings").json().get("payment_due_date", "") == ""
    r = client.post(
        "/api/orders",
        json={"customer_username": "due_tester", "items": [{"product_id": products[2]["id"], "quantity": 1}]},
    )
    assert r.status_code == 201
    assert r.json()["due_date"] is None


def test_tab_stays_open_without_due_date(client, products, admin_headers):
    """Regression for the v1.0.13 due-date change: checkout used to 403 on ANY
    unpaid order, so a customer could only ever buy once. Without a payment due
    date - or with one still days away - the tab must stay open and further
    purchases must be accepted; only an overdue balance blocks."""
    def buy():
        return client.post(
            "/api/orders",
            json={"customer_username": "tab_tester", "items": [{"product_id": products[2]["id"], "quantity": 1}]},
        )

    assert buy().status_code == 201
    assert buy().status_code == 201  # no due date configured -> tab stays open
    lookup = client.get("/api/customers/tab_tester").json()
    assert len(lookup["orders"]) == 2
    assert lookup["balance"] == pytest.approx(products[2]["price"] * 2)

    # a due date set days after the purchase keeps the tab open as well
    assert client.put(
        "/api/settings/payment_due_date",
        json={"key": "payment_due_date", "value": "2099-12-31"},
        headers=admin_headers,
    ).status_code == 200
    try:
        assert buy().status_code == 201
        lookup = client.get("/api/customers/tab_tester").json()
        assert len(lookup["orders"]) == 3
    finally:
        client.put(
            "/api/settings/payment_due_date",
            json={"key": "payment_due_date", "value": ""},
            headers=admin_headers,
        )


def test_checkout_blocked_until_marked_paid(client, products, admin_headers):
    """Once the payment due date has passed, a user with an unpaid order cannot
    buy again until the staff settles their balance."""
    assert client.put(
        "/api/settings/payment_due_date",
        json={"key": "payment_due_date", "value": "2020-01-01"},
        headers=admin_headers,
    ).status_code == 200
    try:
        r = client.post(
            "/api/orders",
            json={"customer_username": "blocked_tester", "items": [{"product_id": products[2]["id"], "quantity": 1}]},
        )
        assert r.status_code == 201

        r = client.post(
            "/api/orders",
            json={"customer_username": "blocked_tester", "items": [{"product_id": products[2]["id"], "quantity": 1}]},
        )
        assert r.status_code == 403
        assert "mark it as paid" in r.json()["detail"]

        # mark paid -> purchase allowed again
        assert client.post(
            "/api/customers/blocked_tester/reset-payment", headers=admin_headers
        ).status_code == 200
        r = client.post(
            "/api/orders",
            json={"customer_username": "blocked_tester", "items": [{"product_id": products[2]["id"], "quantity": 1}]},
        )
        assert r.status_code == 201
    finally:
        client.put(
            "/api/settings/payment_due_date",
            json={"key": "payment_due_date", "value": ""},
            headers=admin_headers,
        )


def test_cancel_preserves_previous_state(client, products):
    """Cancelling an order removes it from the outstanding balance."""
    r = client.post(
        "/api/orders",
        json={"customer_username": "cancel_tester", "items": [{"product_id": products[2]["id"], "quantity": 1}]},
    )
    assert r.status_code == 201
    order_id = r.json()["id"]
    # admin cancels the pending order, releasing the block
    login = client.post(
        "/api/auth/login", json={"username": "admin", "password": ADMIN_PASSWORD}
    ).json()
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    r = client.patch(
        f"/api/orders/{order_id}/status?new_status=cancelled", headers=headers
    )
    assert r.status_code == 200
    r = client.post(
        "/api/orders",
        json={"customer_username": "cancel_tester", "items": [{"product_id": products[2]["id"], "quantity": 1}]},
    )
    assert r.status_code == 201
    assert client.get("/api/customers/cancel_tester").json()["balance"] == pytest.approx(
        products[2]["price"]
    )


def test_payment_due_date_setting_honored(client, admin_headers, products):
    """Setting a payment due date stamps it on new orders and is exposed as the
    customer's next due date; clearing it re-enables "no end date"."""
    from datetime import datetime

    assert client.put(
        "/api/settings/payment_due_date",
        json={"key": "payment_due_date", "value": "2026-10-15"},
        headers=admin_headers,
    ).status_code == 200
    try:
        r = client.post(
            "/api/orders",
            json={"customer_username": "duedate_tester", "items": [{"product_id": products[2]["id"], "quantity": 1}]},
        )
        assert r.status_code == 201
        assert _parse_api_dt(r.json()["due_date"]) == datetime(2026, 10, 15, 23, 59, 59)
        stats = client.get("/api/customers/duedate_tester").json()["stats"]
        assert _parse_api_dt(stats["next_due_date"]) == datetime(2026, 10, 15, 23, 59, 59)
    finally:
        client.put(
            "/api/settings/payment_due_date",
            json={"key": "payment_due_date", "value": ""},
            headers=admin_headers,
        )


def test_customer_monthly_and_weekday_stats(client):
    """special_tester has two orders in the same month -> aggregated stats."""
    lookup = client.get("/api/customers/special_tester").json()
    stats = lookup["stats"]
    assert stats["orders"] == 2
    assert stats["avg_orders_per_month"] == 2.0
    assert {m["month"] for m in stats["orders_per_month"]} == {
        lookup["orders"][0]["created_at"][:7]
    }
    assert stats["orders_per_month"][0]["orders"] == 2
    assert stats["orders_by_weekday"], "weekday aggregation should be filled"
    assert sum(d["orders"] for d in stats["orders_by_weekday"]) == 2
    assert stats["busiest_day"] == stats["orders_by_weekday"][0]["day"]
    assert stats["next_due_date"] is None  # no end date by default


def test_summary_exposes_next_due_date(client, admin_headers):
    summ = client.get("/api/reports/summary", headers=admin_headers).json()
    assert "next_due_date" in summ
    assert summ["next_due_date"] is None  # no due date configured by default
    assert "due_day" not in summ
    assert client.get("/api/reports/summary").status_code == 401  # still protected


# --------------------------------------------------------------------------- #
# Purchase prices, restocks, low-stock alerts and margins
# --------------------------------------------------------------------------- #
def _new_product(client, admin_headers, **fields):
    payload = {
        "name": f"Feature {uuid.uuid4().hex[:8]}",
        "price": 4.0,
        "stock": 2,
        "low_stock_threshold": 3,
        **fields,
    }
    r = client.post("/api/products", json=payload, headers=admin_headers)
    assert r.status_code == 201, r.text
    return r.json()


def _buy(client, username, product_id, quantity=1):
    r = client.post(
        "/api/orders",
        json={
            "customer_username": username,
            "items": [{"product_id": product_id, "quantity": quantity}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_seeded_settings_include_idle_and_backup_defaults(client):
    settings = client.get("/api/settings").json()
    assert settings["kiosk_idle_seconds"] == "90"
    assert settings["backup_interval_hours"] == "24"
    assert settings["backup_keep"] == "7"


def test_cost_price_is_only_visible_to_admins(client, admin_headers):
    product = _new_product(client, admin_headers, cost_price=1.5, barcodes=["cost-secret-1"])
    assert product["cost_price"] == 1.5

    public = {p["id"]: p for p in client.get("/api/products").json()}
    assert public[product["id"]]["cost_price"] is None
    assert all(p["cost_price"] is None for p in public.values())
    assert client.get(f"/api/products/{product['id']}").json()["cost_price"] is None
    assert client.get("/api/products/barcode/cost-secret-1").json()["cost_price"] is None
    # An invalid token is treated as anonymous, not as an error.
    bad = {"Authorization": "Bearer not-a-token"}
    assert client.get("/api/products", headers=bad).status_code == 200

    admin = {p["id"]: p for p in client.get("/api/products", headers=admin_headers).json()}
    assert admin[product["id"]]["cost_price"] == 1.5
    seeded = [p for p in admin.values() if p["name"] == "Wireless Mouse"]
    assert seeded and seeded[0]["cost_price"] is not None


def test_low_stock_uses_each_products_threshold(client, admin_headers):
    low = _new_product(client, admin_headers, stock=3, low_stock_threshold=3)
    high = _new_product(client, admin_headers, stock=4, low_stock_threshold=3)
    custom = _new_product(client, admin_headers, stock=20, low_stock_threshold=25)
    summary = client.get("/api/reports/summary", headers=admin_headers).json()
    alerts = {p["id"]: p for p in summary["low_stock_products"]}
    assert low["id"] in alerts
    assert alerts[low["id"]]["low_stock_threshold"] == 3
    assert high["id"] not in alerts
    assert custom["id"] in alerts
    stocks = [p["stock"] for p in summary["low_stock_products"]]
    assert stocks == sorted(stocks)

    r = client.put(
        f"/api/products/{custom['id']}", json={"is_active": False}, headers=admin_headers
    )
    assert r.status_code == 200
    summary = client.get("/api/reports/summary", headers=admin_headers).json()
    assert custom["id"] not in {p["id"] for p in summary["low_stock_products"]}
    assert client.post(
        "/api/products", json={"name": "Bad", "low_stock_threshold": -1}, headers=admin_headers
    ).status_code == 422


def test_restock_adds_stock_logs_delivery_and_updates_cost(client, admin_headers):
    product = _new_product(client, admin_headers, stock=2, low_stock_threshold=3)
    path = f"/api/products/{product['id']}/restock"

    assert client.post(path, json={"quantity": 5}).status_code == 401
    assert client.post(path, json={"quantity": 0}, headers=admin_headers).status_code == 422
    assert client.post(
        path, json={"quantity": 1, "unit_cost": -1}, headers=admin_headers
    ).status_code == 422
    assert client.post(
        "/api/products/999999/restock", json={"quantity": 1}, headers=admin_headers
    ).status_code == 404

    r = client.post(
        path,
        json={"quantity": 10, "unit_cost": 2.5, "note": "  weekly delivery  "},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    restock = r.json()
    assert restock["quantity"] == 10
    assert restock["unit_cost"] == 2.5
    assert restock["stock_after"] == 12
    assert restock["note"] == "weekly delivery"
    assert restock["created_by"] == "admin"

    # A delivery without a price keeps the last known purchase price.
    r = client.post(path, json={"quantity": 3}, headers=admin_headers)
    assert r.status_code == 201
    assert r.json()["stock_after"] == 15

    updated = client.get(f"/api/products/{product['id']}", headers=admin_headers).json()
    assert updated["stock"] == 15
    assert updated["cost_price"] == 2.5
    summary = client.get("/api/reports/summary", headers=admin_headers).json()
    assert product["id"] not in {p["id"] for p in summary["low_stock_products"]}

    history = client.get(
        f"/api/products/{product['id']}/restocks", headers=admin_headers
    ).json()
    assert [h["quantity"] for h in history] == [3, 10]
    recent = client.get("/api/restocks?limit=5", headers=admin_headers).json()
    assert recent[0]["product_id"] == product["id"]
    assert client.get("/api/restocks").status_code == 401

    entries = client.get(
        "/api/audit?action=product.restock", headers=admin_headers
    ).json()
    assert entries[0]["entity_id"] == str(product["id"])
    assert entries[0]["actor"] == "admin"
    assert "+3" in entries[0]["details"]


def test_orders_snapshot_cost_for_margin_report(client, admin_headers):
    product = _new_product(client, admin_headers, price=5.0, stock=20, cost_price=2.0)
    uncosted = _new_product(client, admin_headers, price=3.0, stock=20)
    order = _buy(client, "margin_tester", product["id"], 2)
    other = _buy(client, "margin_tester", uncosted["id"], 1)
    pending = _buy(client, "margin_tester", product["id"], 1)
    for o in (order, other):
        assert client.patch(
            f"/api/orders/{o['id']}/status?new_status=paid", headers=admin_headers
        ).status_code == 200

    # Changing the purchase price later must not rewrite past margins.
    client.put(f"/api/products/{product['id']}", json={"cost_price": 4.5}, headers=admin_headers)

    report = client.get("/api/reports/margins?period=all&basis=paid", headers=admin_headers).json()
    rows = {r["product"]: r for r in report["products"]}
    row = rows[product["name"]]
    assert row["quantity"] == 2  # paid basis: the pending order is not counted
    sales = client.get("/api/reports/margins?period=all", headers=admin_headers).json()
    sales_row = next(r for r in sales["products"] if r["product"] == product["name"])
    assert (sales_row["quantity"], sales_row["margin"]) == (3, 9.0)  # credit sale counts
    assert row["revenue"] == 10.0
    assert row["cost"] == 4.0
    assert row["margin"] == 6.0
    assert row["margin_pct"] == 60.0
    assert row["uncosted_quantity"] == 0
    no_cost = rows[uncosted["name"]]
    assert no_cost["margin_pct"] is None
    assert no_cost["uncosted_quantity"] == 1
    assert report["totals"]["revenue"] >= 13.0

    month = client.get("/api/reports/margins?period=month&basis=paid", headers=admin_headers).json()
    assert product["name"] in {r["product"] for r in month["products"]}
    assert client.get("/api/reports/margins?period=year", headers=admin_headers).status_code == 422
    assert client.get("/api/reports/margins").status_code == 401
    summary = client.get("/api/reports/summary?basis=paid", headers=admin_headers).json()
    assert summary["margin_month"]["margin"] >= 6.0

    # Unit cost stays private: order lines in the public lookup do not expose it.
    lookup = client.get("/api/customers/margin_tester").json()
    assert all("unit_cost" not in item for o in lookup["orders"] for item in o["items"])
    assert pending["status"] == "pending"

    r = client.get("/api/reports/export.csv?basis=paid", headers=admin_headers)
    rows = list(csv.DictReader(io.StringIO(r.text.lstrip("﻿"))))
    margins = [x for x in rows if x["section"] == "margins" and x["name"] == product["name"]]
    assert {x["period"] for x in margins} == {"month", "all_time"}
    assert all(float(x["amount"]) == 6.0 for x in margins)
    assert any(x["section"] == "margins" and x["record"] == "store_total" for x in rows)
    inventory = [x for x in rows if x["section"] == "inventory" and x["name"] == product["name"]]
    assert "cost price 4.5" in inventory[0]["details"]
    assert any(x["section"] == "restock_needed" for x in rows)


# --------------------------------------------------------------------------- #
# Time-limited specials
# --------------------------------------------------------------------------- #
def test_special_follows_its_schedule(client, admin_headers):
    from timeutil import utcnow

    today = utcnow().date()
    tomorrow = (today + timedelta(days=1)).isoformat()
    yesterday = (today - timedelta(days=1)).isoformat()
    product = _new_product(
        client,
        admin_headers,
        price=10.0,
        stock=10,
        is_weekly_special=True,
        special_price=6.0,
        special_starts_on=tomorrow,
    )
    assert product["special_active"] is False
    assert _buy(client, "schedule_tester", product["id"])["total"] == 10.0

    r = client.put(
        f"/api/products/{product['id']}",
        json={"special_starts_on": yesterday, "special_ends_on": today.isoformat()},
        headers=admin_headers,
    )
    assert r.status_code == 200
    assert r.json()["special_active"] is True
    public = {p["id"]: p for p in client.get("/api/products").json()}
    assert public[product["id"]]["special_active"] is True
    assert _buy(client, "schedule_tester", product["id"])["total"] == 6.0

    r = client.put(
        f"/api/products/{product['id']}",
        json={"special_ends_on": yesterday},
        headers=admin_headers,
    )
    assert r.status_code == 200
    assert r.json()["special_active"] is False

    # An end before the start is rejected, also when only one side changes.
    assert client.put(
        f"/api/products/{product['id']}",
        json={"special_starts_on": tomorrow, "special_ends_on": yesterday},
        headers=admin_headers,
    ).status_code == 422
    assert client.put(
        f"/api/products/{product['id']}",
        json={"special_starts_on": tomorrow},
        headers=admin_headers,
    ).status_code == 422
    unchanged = client.get(f"/api/products/{product['id']}").json()
    assert unchanged["special_starts_on"] == yesterday
    assert client.post(
        "/api/products",
        json={"name": "Bad window", "special_starts_on": tomorrow, "special_ends_on": yesterday},
        headers=admin_headers,
    ).status_code == 422

    # Clearing both dates makes the special open-ended again.
    r = client.put(
        f"/api/products/{product['id']}",
        json={"special_starts_on": None, "special_ends_on": None},
        headers=admin_headers,
    )
    assert r.json()["special_active"] is True


# --------------------------------------------------------------------------- #
# Audit log
# --------------------------------------------------------------------------- #
def test_payment_and_admin_changes_are_audited(client, admin_headers):
    product = _new_product(client, admin_headers, price=2.0, stock=10)
    first = _buy(client, "audit_tester", product["id"])
    second = _buy(client, "audit_tester", product["id"])

    assert client.get("/api/audit").status_code == 401

    client.patch(f"/api/orders/{first['id']}/status?new_status=cancelled", headers=admin_headers)
    entry = client.get("/api/audit?action=order.", headers=admin_headers).json()[0]
    assert entry["action"] == "order.cancelled"
    assert entry["entity_id"] == str(first["id"])
    assert "pending -> cancelled" in entry["details"]
    assert "stock restored" in entry["details"]

    client.post("/api/customers/audit_tester/reset-payment", headers=admin_headers)
    entry = client.get("/api/audit?action=customer.", headers=admin_headers).json()[0]
    assert entry["action"] == "customer.reset_payment"
    assert entry["actor"] == "admin"
    assert f"#{second['id']}" in entry["details"]

    # Nothing pending -> nothing to record.
    before = len(client.get("/api/audit?action=customer.", headers=admin_headers).json())
    client.post("/api/customers/audit_tester/reset-payment", headers=admin_headers)
    assert len(client.get("/api/audit?action=customer.", headers=admin_headers).json()) == before

    _buy(client, "audit_tester", product["id"])
    client.put(
        "/api/settings/customer_self_service_payment",
        json={"key": "customer_self_service_payment", "value": "true"},
        headers=admin_headers,
    )
    try:
        assert client.post("/api/customers/audit_tester/self-mark-paid").status_code == 200
    finally:
        client.put(
            "/api/settings/customer_self_service_payment",
            json={"key": "customer_self_service_payment", "value": "false"},
            headers=admin_headers,
        )
    entry = client.get("/api/audit?action=customer.", headers=admin_headers).json()[0]
    assert entry["action"] == "customer.self_mark_paid"
    assert entry["actor"] == "kiosk"

    settings_entries = client.get("/api/audit?action=settings.", headers=admin_headers).json()
    assert settings_entries[0]["entity_id"] == "customer_self_service_payment"
    assert settings_entries[0]["details"] == "customer_self_service_payment: true -> false"
    # Saving an unchanged value is not logged.
    client.put(
        "/api/settings/customer_self_service_payment",
        json={"key": "customer_self_service_payment", "value": "false"},
        headers=admin_headers,
    )
    assert len(client.get("/api/audit?action=settings.", headers=admin_headers).json()) == len(
        settings_entries
    )

    client.put(f"/api/products/{product['id']}", json={"price": 2.5}, headers=admin_headers)
    entry = client.get("/api/audit?action=product.update", headers=admin_headers).json()[0]
    assert "price: 2.0 -> 2.5" in entry["details"]

    r = client.post(
        "/api/users",
        json={"username": "audited_user", "password": "audited-password"},
        headers=admin_headers,
    )
    user_id = r.json()["id"]
    client.put(f"/api/users/{user_id}", json={"password": "another-password"}, headers=admin_headers)
    client.delete(f"/api/users/{user_id}", headers=admin_headers)
    actions = [e["action"] for e in client.get("/api/audit?action=user.", headers=admin_headers).json()]
    assert actions[:3] == ["user.delete", "user.update", "user.create"]
    log = client.get("/api/audit?limit=1000", headers=admin_headers).json()
    assert all("another-password" not in e["details"] for e in log)
    assert len(client.get("/api/audit?limit=2", headers=admin_headers).json()) == 2


# --------------------------------------------------------------------------- #
# Buy again (favorites)
# --------------------------------------------------------------------------- #
def test_lookup_lists_most_bought_products_as_favorites(client, admin_headers):
    a = _new_product(client, admin_headers, name=f"Fav A {uuid.uuid4().hex[:6]}", stock=50)
    b = _new_product(client, admin_headers, name=f"Fav B {uuid.uuid4().hex[:6]}", stock=50)
    c = _new_product(client, admin_headers, name=f"Fav C {uuid.uuid4().hex[:6]}", stock=50)
    gone = _new_product(client, admin_headers, name=f"Fav D {uuid.uuid4().hex[:6]}", stock=50)
    _buy(client, "favorite_tester", a["id"], 3)
    _buy(client, "favorite_tester", b["id"], 1)
    _buy(client, "favorite_tester", gone["id"], 5)
    cancelled = _buy(client, "favorite_tester", c["id"], 9)
    client.patch(
        f"/api/orders/{cancelled['id']}/status?new_status=cancelled", headers=admin_headers
    )
    client.put(f"/api/products/{gone['id']}", json={"is_active": False}, headers=admin_headers)

    favorites = client.get("/api/customers/favorite_tester").json()["favorites"]
    assert [f["product_id"] for f in favorites] == [a["id"], b["id"]]
    assert favorites[0] == {"product_id": a["id"], "name": a["name"], "quantity": 3}

    for i in range(6):
        p = _new_product(client, admin_headers, name=f"Fav many {i} {uuid.uuid4().hex[:6]}", stock=5)
        _buy(client, "favorite_tester", p["id"])
    assert len(client.get("/api/customers/favorite_tester").json()["favorites"]) == 5


# --------------------------------------------------------------------------- #
# Backups and system status
# --------------------------------------------------------------------------- #
def test_backups_create_list_download_and_prune(client, admin_headers):
    import backups
    from database import engine

    assert client.post("/api/system/backups").status_code == 401
    client.put(
        "/api/settings/backup_keep", json={"key": "backup_keep", "value": "2"}, headers=admin_headers
    )
    try:
        names = []
        for _ in range(3):
            r = client.post("/api/system/backups", headers=admin_headers)
            assert r.status_code == 201, r.text
            names.append(r.json()["name"])
        assert len(set(names)) == 3

        info = client.get("/api/system/backups", headers=admin_headers).json()
        assert info["supported"] is True
        assert info["keep"] == 2
        assert info["count"] == 2
        assert [item["name"] for item in info["items"]] == [names[2], names[1]]
        assert info["last_backup_at"] is not None

        r = client.get(f"/api/system/backups/{names[2]}", headers=admin_headers)
        assert r.status_code == 200
        assert r.content.startswith(b"SQLite format 3")
        assert client.get(f"/api/system/backups/{names[0]}", headers=admin_headers).status_code == 404
        assert client.get("/api/system/backups/..%2Fkiosk.db", headers=admin_headers).status_code == 404
        assert client.get("/api/system/backups/kiosk.db", headers=admin_headers).status_code == 404
        assert client.get(f"/api/system/backups/{names[2]}").status_code == 401

        actions = [e["action"] for e in client.get("/api/audit?action=backup.", headers=admin_headers).json()]
        assert actions[0] == "backup.download"
        assert actions.count("backup.create") == 3

        # The scheduler only acts when a backup is due.
        scheduler = backups.BackupScheduler(engine, lambda: next(_session()))
        assert scheduler.run_once() is None  # a backup was just taken
        assert backups.backup_due(engine, 0) is False
    finally:
        client.put(
            "/api/settings/backup_keep", json={"key": "backup_keep", "value": "7"}, headers=admin_headers
        )
        for item in backups.list_backups(engine):
            os.remove(os.path.join(backups.backup_dir(engine), item["name"]))


def _session():
    from database import SessionLocal

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_backup_scheduler_takes_a_backup_when_none_exists(client, admin_headers):
    import backups
    from database import SessionLocal, engine

    scheduler = backups.BackupScheduler(engine, SessionLocal)
    try:
        assert backups.list_backups(engine) == []
        result = scheduler.run_once()
        assert result is not None
        assert [b["name"] for b in backups.list_backups(engine)] == [result["name"]]
        assert scheduler.run_once() is None
    finally:
        for item in backups.list_backups(engine):
            os.remove(os.path.join(backups.backup_dir(engine), item["name"]))


def test_system_status_reports_health(client, admin_headers):
    assert client.get("/api/system/status").status_code == 401
    status = client.get("/api/system/status", headers=admin_headers).json()
    assert status["version"] == os.environ.get("APP_VERSION", "dev")
    assert status["database"]["engine"] == "sqlite"
    assert status["database"]["size_bytes"] > 0
    assert status["uptime_seconds"] >= 0
    assert status["counts"]["products"] >= status["counts"]["active_products"] > 0
    assert status["counts"]["low_stock_products"] >= 1
    assert status["counts"]["users"] >= 1
    assert status["backups"]["supported"] is True
    assert status["backups"]["interval_hours"] == 24
    assert status["last_activity"]["actor"]


def test_release_info_reads_build_file_and_env_wins(tmp_path, monkeypatch):
    from routers import system

    monkeypatch.delenv("APP_VERSION", raising=False)
    monkeypatch.delenv("GIT_COMMIT", raising=False)
    monkeypatch.setattr(system, "RELEASE_FILE", str(tmp_path / "missing.json"))
    assert system.release_info() == {"version": "dev", "commit": ""}

    release = tmp_path / "release.json"
    release.write_text('{"version": "1.2.3", "commit": "abc123"}\n')
    monkeypatch.setattr(system, "RELEASE_FILE", str(release))
    assert system.release_info() == {"version": "1.2.3", "commit": "abc123"}

    monkeypatch.setenv("APP_VERSION", "9.9.9")
    assert system.release_info() == {"version": "9.9.9", "commit": "abc123"}

    release.write_text("not json")
    monkeypatch.delenv("APP_VERSION")
    assert system.release_info() == {"version": "dev", "commit": ""}


# --------------------------------------------------------------------------- #
# Security regression tests
# --------------------------------------------------------------------------- #
# Endpoints that are public by design (kiosk + login). Everything else must
# reject requests without a valid admin token.
PUBLIC_ENDPOINTS = {
    ("GET", "/api/health"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/login/form"),
    ("GET", "/api/categories"),
    ("GET", "/api/products"),
    ("GET", "/api/products/{product_id}"),
    ("GET", "/api/products/barcode/{barcode}"),
    ("GET", "/api/settings"),
    ("POST", "/api/orders"),
    ("GET", "/api/customers/suggest"),
    ("GET", "/api/customers/{username}"),
    ("POST", "/api/customers/{username}/self-mark-paid"),
    ("POST", "/api/customers/{username}/pin"),
}


def _protected_endpoints(client):
    import re

    paths = client.app.openapi()["paths"]
    for path, operations in paths.items():
        for method in operations:
            method = method.upper()
            if (method, path) in PUBLIC_ENDPOINTS:
                continue
            yield method, path, re.sub(r"\{[^}]+\}", "1", path)


def test_every_non_public_endpoint_requires_a_valid_token(client, admin_headers):
    import jwt

    from config import settings

    endpoints = list(_protected_endpoints(client))
    assert len(endpoints) > 30, "the route sweep should see the whole API"
    forged = jwt.encode(
        {"sub": "admin"}, "not-the-secret-but-long-enough-for-hs256", algorithm="HS256"
    )
    unsigned = jwt.encode({"sub": "admin"}, None, algorithm="none")
    expired = jwt.encode(
        {"sub": "admin", "exp": 1}, settings.secret_key, algorithm=settings.algorithm
    )
    ghost = jwt.encode(
        {"sub": "no-such-user"}, settings.secret_key, algorithm=settings.algorithm
    )
    for headers in (
        {},
        {"Authorization": "Bearer garbage"},
        {"Authorization": f"Bearer {forged}"},
        {"Authorization": f"Bearer {unsigned}"},
        {"Authorization": f"Bearer {expired}"},
        {"Authorization": f"Bearer {ghost}"},
    ):
        for method, path, url in endpoints:
            r = client.request(method, url, headers=headers, json={})
            assert r.status_code == 401, f"{method} {path} with {headers or 'no token'}: {r.status_code}"


def test_login_checks_a_password_hash_even_for_unknown_users(client, monkeypatch):
    """Unknown usernames must cost the same bcrypt check as wrong passwords,
    so response times do not reveal which admin usernames exist."""
    import security

    calls = []
    real = security.bcrypt.checkpw
    monkeypatch.setattr(
        security.bcrypt, "checkpw", lambda pw, h: calls.append(1) or real(pw, h)
    )
    from database import SessionLocal

    db = SessionLocal()
    try:
        assert security.authenticate_user(db, "nobody-here", "whatever-password") is None
    finally:
        db.close()
    assert calls, "no password hash was checked for an unknown username"


def test_password_change_revokes_existing_tokens(client, admin_headers):
    r = client.post(
        "/api/users",
        json={"username": "rotating_user", "password": "first-password"},
        headers=admin_headers,
    )
    user_id = r.json()["id"]
    login = client.post(
        "/api/auth/login", json={"username": "rotating_user", "password": "first-password"}
    )
    old = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=old).status_code == 200

    client.put(f"/api/users/{user_id}", json={"password": "second-password"}, headers=admin_headers)
    assert client.get("/api/auth/me", headers=old).status_code == 401

    fresh = client.post(
        "/api/auth/login", json={"username": "rotating_user", "password": "second-password"}
    )
    new = {"Authorization": f"Bearer {fresh.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=new).status_code == 200
    # Changing only the display name keeps sessions alive.
    client.put(f"/api/users/{user_id}", json={"full_name": "Rotating"}, headers=admin_headers)
    assert client.get("/api/auth/me", headers=new).status_code == 200
    client.delete(f"/api/users/{user_id}", headers=admin_headers)


def test_new_customer_usernames_are_validated(client, products):
    item = [{"product_id": products[6]["id"], "quantity": 1}]

    def buy(name):
        return client.post("/api/orders", json={"customer_username": name, "items": item})

    assert buy("x" * 65).status_code == 422
    assert buy("ali​ce").status_code == 422  # invisible look-alike of "alice"
    assert buy("bad\x00name").status_code == 422
    assert buy("tab\tname").status_code == 422
    assert buy("   ").status_code in (400, 422)
    ok = buy("  Åsa Öberg  ")
    assert ok.status_code == 201, ok.text
    assert ok.json()["customer_username"] == "åsa öberg"
    assert buy("x" * 64).status_code == 201


def test_customer_suggest_treats_wildcards_literally(client):
    assert client.get("/api/customers/suggest?q=%25").json() == []
    assert client.get("/api/customers/suggest?q=_").json() == []
    assert "alice" in client.get("/api/customers/suggest?q=ali").json()


def test_product_prices_cannot_be_negative(client, admin_headers):
    for field in ("price", "special_price"):
        r = client.post(
            "/api/products", json={"name": "Negative", field: -1}, headers=admin_headers
        )
        assert r.status_code == 422, field


# --------------------------------------------------------------------------- #
# Customer PINs and kiosk settings
# --------------------------------------------------------------------------- #
def test_barcode_scanning_is_off_by_default(client):
    assert client.get("/api/settings").json()["kiosk_barcode_scanning"] == "false"


def _pin_customer(client, products, name):
    item = [{"product_id": products[6]["id"], "quantity": 1}]
    r = client.post("/api/orders", json={"customer_username": name, "items": item})
    assert r.status_code == 201, r.text
    return item


def test_pin_is_stored_as_peppered_argon2id(client, products):
    import stat

    import pins
    from argon2 import PasswordHasher
    from database import SessionLocal
    from models import Customer

    _pin_customer(client, products, "pin_storage")
    # "1234\n" used to pass: "$" also matches before a trailing newline.
    for bad in ("123", "123456789", "12a4", "", " 1234", "1234 ", "1234\n", "12345678\n", "١٢٣٤"):
        r = client.post("/api/customers/pin_storage/pin", json={"pin": bad})
        assert r.status_code == 422, bad
    assert client.post("/api/customers/pin_storage/pin", json={"pin": "4821"}).json() == {
        "username": "pin_storage",
        "has_pin": True,
    }

    db = SessionLocal()
    try:
        stored = db.query(Customer).filter_by(username="pin_storage").one().pin_hash
    finally:
        db.close()
    assert stored.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert "4821" not in stored
    # The hash is over HMAC(pepper, pin), so the database alone is not enough:
    # hashing guesses without the pepper never matches.
    try:
        PasswordHasher().verify(stored, "4821")
        raise AssertionError("PIN verified without the pepper")
    except Exception as exc:
        assert type(exc).__name__ == "VerifyMismatchError"
    assert pins.verify_pin(stored, "4821")
    assert not pins.verify_pin(stored, "4822")
    key = Path(pins.pepper_path())
    assert key.exists() and stat.S_IMODE(key.stat().st_mode) == 0o600
    # Backups copy only the database, never the pepper.
    assert key.name == "pin_pepper.key"


def test_pin_protects_lookup_orders_and_self_payment(client, products, admin_headers):
    item = _pin_customer(client, products, "pin_guarded")
    client.post("/api/customers/pin_guarded/pin", json={"pin": "246810"})

    r = client.get("/api/customers/pin_guarded")
    assert (r.status_code, r.json()["detail"]) == (428, "PIN required")
    r = client.get("/api/customers/pin_guarded", headers={"X-Customer-PIN": "111111"})
    assert (r.status_code, r.json()["detail"]) == (403, "Wrong PIN")
    r = client.get("/api/customers/pin_guarded", headers={"X-Customer-PIN": "246810"})
    assert r.status_code == 200
    assert r.json()["customer"]["has_pin"] is True
    # Suggestions still only reveal the username.
    assert client.get("/api/customers/suggest?q=pin_gu").json() == ["pin_guarded"]

    order = {"customer_username": "pin_guarded", "items": item}
    assert client.post("/api/orders", json=order).status_code == 428
    assert client.post("/api/orders", json={**order, "customer_pin": "000000"}).status_code == 403
    assert client.post("/api/orders", json={**order, "customer_pin": "246810"}).status_code == 201
    # An admin token never unlocks the kiosk order flow ...
    assert client.post("/api/orders", json=order, headers=admin_headers).status_code == 428
    # ... and unlocks a lookup only when the admin panel asks explicitly.
    assert client.get("/api/customers/pin_guarded", headers=admin_headers).status_code == 428
    assert client.get(
        "/api/customers/pin_guarded?as_admin=true", headers=admin_headers
    ).status_code == 200
    assert client.get("/api/customers/pin_guarded?as_admin=true").status_code == 428
    listing = {c["username"]: c for c in client.get("/api/customers", headers=admin_headers).json()}
    assert listing["pin_guarded"]["has_pin"] is True

    client.put(
        "/api/settings/customer_self_service_payment",
        json={"key": "customer_self_service_payment", "value": "true"},
        headers=admin_headers,
    )
    try:
        assert client.post("/api/customers/pin_guarded/self-mark-paid").status_code == 428
        r = client.post(
            "/api/customers/pin_guarded/self-mark-paid", headers={"X-Customer-PIN": "246810"}
        )
        assert r.status_code == 200 and r.json()["settled"] == 2  # first buy + PIN order
    finally:
        client.put(
            "/api/settings/customer_self_service_payment",
            json={"key": "customer_self_service_payment", "value": "false"},
            headers=admin_headers,
        )


def test_wrong_pins_lock_the_customer(client, products, admin_headers):
    from datetime import timedelta

    from database import SessionLocal
    from models import Customer
    from timeutil import utcnow

    _pin_customer(client, products, "pin_locker")
    client.post("/api/customers/pin_locker/pin", json={"pin": "1357"})
    wrong = {"X-Customer-PIN": "9999"}
    right = {"X-Customer-PIN": "1357"}

    # A correct PIN in between resets the counter.
    for _ in range(4):
        assert client.get("/api/customers/pin_locker", headers=wrong).status_code == 403
    assert client.get("/api/customers/pin_locker", headers=right).status_code == 200
    for _ in range(4):
        assert client.get("/api/customers/pin_locker", headers=wrong).status_code == 403
    assert client.get("/api/customers/pin_locker", headers=wrong).status_code == 403  # 5th
    r = client.get("/api/customers/pin_locker", headers=right)
    assert r.status_code == 429 and "Try again" in r.json()["detail"]
    assert client.post(
        "/api/orders",
        json={"customer_username": "pin_locker", "items": [{"product_id": products[6]["id"], "quantity": 1}],
              "customer_pin": "1357"},
    ).status_code == 429
    entry = client.get("/api/audit?action=customer.pin_locked", headers=admin_headers).json()[0]
    assert entry["entity_id"] == "pin_locker"

    db = SessionLocal()
    try:
        customer = db.query(Customer).filter_by(username="pin_locker").one()
        customer.pin_locked_until = utcnow() - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()
    assert client.get("/api/customers/pin_locker", headers=right).status_code == 200


def test_changing_a_pin_requires_the_current_one(client, products):
    _pin_customer(client, products, "pin_changer")
    assert client.post("/api/customers/pin_changer/pin", json={"pin": "5555"}).status_code == 200
    assert client.post("/api/customers/pin_changer/pin", json={"pin": "6666"}).status_code == 428
    assert client.post(
        "/api/customers/pin_changer/pin", json={"pin": "6666", "current_pin": "1111"}
    ).status_code == 403
    assert client.post(
        "/api/customers/pin_changer/pin", json={"pin": "6666", "current_pin": "5555"}
    ).status_code == 200
    assert client.get("/api/customers/pin_changer", headers={"X-Customer-PIN": "5555"}).status_code == 403
    assert client.get("/api/customers/pin_changer", headers={"X-Customer-PIN": "6666"}).status_code == 200
    assert client.post("/api/customers/nobody_here/pin", json={"pin": "1234"}).status_code == 404


def test_admin_resets_a_pin_only_when_nothing_is_owed(client, products, admin_headers):
    item = _pin_customer(client, products, "pin_forgetter")  # leaves a pending order
    client.post("/api/customers/pin_forgetter/pin", json={"pin": "8080"})

    assert client.post("/api/customers/pin_forgetter/reset-pin").status_code == 401
    r = client.post("/api/customers/pin_forgetter/reset-pin", headers=admin_headers)
    assert r.status_code == 409 and "unpaid" in r.json()["detail"]
    assert client.get("/api/customers/pin_forgetter").status_code == 428

    client.post("/api/customers/pin_forgetter/reset-payment", headers=admin_headers)
    r = client.post("/api/customers/pin_forgetter/reset-pin", headers=admin_headers)
    assert r.json() == {"username": "pin_forgetter", "has_pin": False}
    lookup = client.get("/api/customers/pin_forgetter")
    assert lookup.status_code == 200 and lookup.json()["customer"]["has_pin"] is False
    assert client.post(
        "/api/orders", json={"customer_username": "pin_forgetter", "items": item}
    ).status_code == 201

    actions = [e["action"] for e in client.get("/api/audit?action=customer.pin", headers=admin_headers).json()]
    assert "customer.pin_reset" in actions and "customer.pin_set" in actions


# ---- Stock consistency: the stock must only move with real sales and deliveries.
# Invariant: stock == start + deliveries + count adjustments - units in orders that
# are not cancelled.


def _expected_stock(product_id, start):
    from sqlalchemy import text

    from database import SessionLocal

    db = SessionLocal()
    try:
        sold = db.execute(text(
            "SELECT COALESCE(SUM(oi.quantity), 0) FROM order_items oi "
            "JOIN orders o ON o.id = oi.order_id "
            "WHERE oi.product_id = :p AND o.status != 'cancelled'"
        ), {"p": product_id}).scalar()
        delivered = db.execute(text(
            "SELECT COALESCE(SUM(quantity), 0) FROM restocks WHERE product_id = :p"
        ), {"p": product_id}).scalar()
        counted = db.execute(text(
            "SELECT COALESCE(SUM(difference), 0) FROM stock_adjustments WHERE product_id = :p"
        ), {"p": product_id}).scalar()
    finally:
        db.close()
    return start + delivered + counted - sold


def _stock(client, product_id):
    return client.get(f"/api/products/{product_id}").json()["stock"]


def _in_parallel(*calls):
    """Run each call(client) at the same moment, each with its own client."""
    from fastapi.testclient import TestClient
    from main import app

    barrier = threading.Barrier(len(calls))

    def run(call):
        with TestClient(app) as c:
            barrier.wait()
            return call(c)

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(run, calls))


def _set_status(c, order_id, status, headers, expected=None):
    params = {"new_status": status}
    if expected:
        params["expected_status"] = expected
    return c.patch(f"/api/orders/{order_id}/status", params=params, headers=headers)


def test_a_cancelled_order_cannot_be_reopened_or_paid(client, admin_headers):
    pid = _new_product(client, admin_headers, stock=100)["id"]
    order = _buy(client, f"stock_reopen_{uuid.uuid4().hex[:6]}", pid, 5)
    assert _set_status(client, order["id"], "cancelled", admin_headers).status_code == 200
    # Reopening it would count its items as sold while they are back in stock.
    assert _set_status(client, order["id"], "pending", admin_headers).status_code == 409
    assert _set_status(client, order["id"], "paid", admin_headers).status_code == 409
    assert _set_status(client, order["id"], "cancelled", admin_headers).status_code == 200
    assert _stock(client, pid) == 100 == _expected_stock(pid, 100)


def test_undoing_a_payment_then_cancelling_restores_stock_once(client, admin_headers):
    pid = _new_product(client, admin_headers, stock=100)["id"]
    order = _buy(client, f"stock_undo_{uuid.uuid4().hex[:6]}", pid, 2)
    for status in ("paid", "pending", "cancelled"):
        assert _set_status(client, order["id"], status, admin_headers).status_code == 200
    assert _stock(client, pid) == 100 == _expected_stock(pid, 100)


def test_cancel_meant_for_a_pending_order_never_cancels_a_paid_one(client, admin_headers):
    pid = _new_product(client, admin_headers, stock=100)["id"]
    user = f"stock_expect_{uuid.uuid4().hex[:6]}"
    order = _buy(client, user, pid, 2)
    client.post(f"/api/customers/{user}/reset-payment", headers=admin_headers)
    r = _set_status(client, order["id"], "cancelled", admin_headers, expected="pending")
    assert r.status_code == 409 and "already paid" in r.json()["detail"]
    assert client.get(f"/api/customers/{user}").json()["orders"][0]["status"] == "paid"
    assert _stock(client, pid) == 98 == _expected_stock(pid, 100)


def test_double_clicked_cancel_restores_stock_once(client, admin_headers):
    pid = _new_product(client, admin_headers, stock=100)["id"]
    for _ in range(5):
        order = _buy(client, f"stock_dbl_{uuid.uuid4().hex[:6]}", pid, 3)
        codes = [r.status_code for r in _in_parallel(*[
            lambda c, o=order: _set_status(c, o["id"], "cancelled", admin_headers, expected="pending")
        ] * 2)]
        assert 200 in codes and set(codes) <= {200, 409}
    assert _stock(client, pid) == 100 == _expected_stock(pid, 100)


def test_cancel_racing_reset_payment_keeps_stock_consistent(client, admin_headers):
    pid = _new_product(client, admin_headers, stock=100)["id"]
    for _ in range(5):
        user = f"stock_race_{uuid.uuid4().hex[:6]}"
        order = _buy(client, user, pid, 2)
        _in_parallel(
            lambda c, o=order: _set_status(c, o["id"], "cancelled", admin_headers, expected="pending"),
            lambda c, u=user: c.post(f"/api/customers/{u}/reset-payment", headers=admin_headers),
        )
        assert _stock(client, pid) == _expected_stock(pid, 100)


def test_saving_a_product_form_never_overwrites_sales(client, admin_headers):
    pid = _new_product(client, admin_headers, stock=50)["id"]
    shown = _stock(client, pid)  # the admin opens the form
    for _ in range(3):
        _buy(client, f"stock_form_{uuid.uuid4().hex[:6]}", pid)

    # Price changed, stock left alone: the form does not send the stock.
    assert client.put(f"/api/products/{pid}", json={"price": 5.0}, headers=admin_headers).status_code == 200
    assert _stock(client, pid) == 47

    # Stock changed in the stale form: refused, nothing saved.
    r = client.put(
        f"/api/products/{pid}",
        json={"stock": 60, "expected_stock": shown, "price": 6.0},
        headers=admin_headers,
    )
    assert r.status_code == 409 and "changed to 47" in r.json()["detail"]
    product = client.get(f"/api/products/{pid}").json()
    assert (product["stock"], product["price"]) == (47, 5.0)

    # With the current value it is a deliberate stock count and is saved.
    r = client.put(
        f"/api/products/{pid}", json={"stock": 60, "expected_stock": 47}, headers=admin_headers
    )
    assert r.status_code == 200 and r.json()["stock"] == 60


def test_deliveries_and_cancels_racing_sales_keep_stock_consistent(client, admin_headers):
    pid = _new_product(client, admin_headers, stock=200)["id"]

    def sale(c):
        return c.post("/api/orders", json={
            "customer_username": f"stock_rush_{uuid.uuid4().hex[:6]}",
            "items": [{"product_id": pid, "quantity": 1}],
        })

    for _ in range(4):
        order = _buy(client, f"stock_rush_{uuid.uuid4().hex[:6]}", pid, 2)
        _in_parallel(
            lambda c: c.post(f"/api/products/{pid}/restock", json={"quantity": 5}, headers=admin_headers),
            lambda c, o=order: _set_status(c, o["id"], "cancelled", admin_headers, expected="pending"),
            sale, sale, sale,
        )
        assert _stock(client, pid) == _expected_stock(pid, 200)
    deliveries = client.get(f"/api/products/{pid}/restocks", headers=admin_headers).json()
    assert len(deliveries) == 4


def test_simultaneous_first_purchases_of_a_new_customer_both_succeed(client, admin_headers):
    pid = _new_product(client, admin_headers, stock=10)["id"]
    user = f"stock_newbie_{uuid.uuid4().hex[:6]}"
    results = _in_parallel(*[
        lambda c: c.post("/api/orders", json={
            "customer_username": user, "items": [{"product_id": pid, "quantity": 1}],
        })
    ] * 2)
    assert [r.status_code for r in results] == [201, 201]
    assert len(client.get(f"/api/customers/{user}").json()["orders"]) == 2
    assert _stock(client, pid) == 8 == _expected_stock(pid, 10)


# ---- Inventory counts, shrinkage and reorder suggestions.


def _count(client, headers, *items):
    r = client.post("/api/inventory/counts", json={"items": list(items)}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_inventory_count_sets_stock_and_records_the_difference(client, admin_headers):
    product = _new_product(client, admin_headers, stock=20, cost_price=1.5)
    pid = product["id"]
    _buy(client, f"count_{uuid.uuid4().hex[:6]}", pid, 2)  # system now says 18

    result = _count(client, admin_headers, {
        "product_id": pid, "counted": 15, "expected_stock": 18, "note": "shelf count",
    })
    assert result["conflicts"] == []
    (adj,) = result["applied"]
    assert (adj["expected"], adj["counted"], adj["difference"], adj["reason"]) == (18, 15, -3, "shrinkage")
    assert adj["unit_cost"] == 1.5 and adj["created_by"] == "admin"
    assert _stock(client, pid) == 15 == _expected_stock(pid, 20)

    # A surplus defaults to "miscount", an exact match is recorded as "match".
    assert _count(client, admin_headers, {"product_id": pid, "counted": 16, "expected_stock": 15})["applied"][0]["reason"] == "miscount"
    assert _count(client, admin_headers, {"product_id": pid, "counted": 16, "expected_stock": 16})["applied"][0]["reason"] == "match"

    latest = client.get("/api/inventory/adjustments?limit=3", headers=admin_headers).json()
    assert [a["difference"] for a in latest] == [0, 1, -3]
    details = [e["details"] for e in client.get("/api/audit?action=product.count", headers=admin_headers).json()]
    assert any("counted 15, system 18 (-3, shrinkage)" in d for d in details)


def test_inventory_count_never_overwrites_a_sale_made_during_the_count(client, admin_headers):
    a = _new_product(client, admin_headers, stock=10)["id"]
    b = _new_product(client, admin_headers, stock=10)["id"]
    _buy(client, f"count_race_{uuid.uuid4().hex[:6]}", a)  # sold while the sheet said 10
    result = _count(
        client, admin_headers,
        {"product_id": a, "counted": 7, "expected_stock": 10},
        {"product_id": b, "counted": 8, "expected_stock": 10, "reason": "damaged"},
    )
    assert result["conflicts"] == [
        {"product_id": a, "product_name": result["conflicts"][0]["product_name"],
         "expected_stock": 10, "current_stock": 9}
    ]
    assert [x["product_id"] for x in result["applied"]] == [b]
    assert _stock(client, a) == 9 == _expected_stock(a, 10)
    assert _stock(client, b) == 8 == _expected_stock(b, 10)


def test_inventory_count_validation_and_auth(client, admin_headers):
    pid = _new_product(client, admin_headers, stock=5)["id"]
    item = {"product_id": pid, "counted": 4, "expected_stock": 5}
    assert client.post("/api/inventory/counts", json={"items": [item]}).status_code == 401
    for bad in ({**item, "counted": -1}, {**item, "reason": "stolen-by-aliens"}):
        r = client.post("/api/inventory/counts", json={"items": [bad]}, headers=admin_headers)
        assert r.status_code == 422
    assert client.post("/api/inventory/counts", json={"items": []}, headers=admin_headers).status_code == 422
    missing = _count(client, admin_headers, {"product_id": 999999, "counted": 1, "expected_stock": 1})
    assert missing["applied"] == [] and missing["conflicts"][0]["current_stock"] is None
    assert _stock(client, pid) == 5


def test_shrinkage_report_values_missing_units_at_cost(client, admin_headers):
    before = client.get("/api/reports/shrinkage?period=all", headers=admin_headers).json()["totals"]
    pid = _new_product(client, admin_headers, stock=30, cost_price=2.0)["id"]
    _count(client, admin_headers, {"product_id": pid, "counted": 26, "expected_stock": 30, "reason": "expired"})
    _count(client, admin_headers, {"product_id": pid, "counted": 27, "expected_stock": 26})
    report = client.get("/api/reports/shrinkage?period=month", headers=admin_headers).json()
    row = next(r for r in report["products"] if r["product_id"] == pid)
    assert (row["units_lost"], row["units_found"], row["value_lost"], row["counts"]) == (4, 1, 8.0, 2)
    assert report["by_reason"]["expired"] >= 4
    after = client.get("/api/reports/shrinkage?period=all", headers=admin_headers).json()["totals"]
    assert after["units_lost"] - before["units_lost"] == 4
    assert after["value_lost"] - before["value_lost"] == 8.0
    assert client.get("/api/reports/shrinkage?period=decade", headers=admin_headers).status_code == 422


def test_reorder_suggests_enough_for_the_cover_period(client, admin_headers):
    pid = _new_product(client, admin_headers, stock=40, low_stock_threshold=3, cost_price=0.5)["id"]
    for _ in range(4):
        _buy(client, f"reorder_{uuid.uuid4().hex[:6]}", pid, 7)  # 28 sold -> 12 left
    data = client.get("/api/reports/reorder?days=28&cover_days=14", headers=admin_headers).json()
    row = next(r for r in data["products"] if r["product_id"] == pid)
    # 28 sold in 28 days = 1/day; 14 days of cover + threshold 3 - stock 12 = 5.
    assert (row["sold"], row["per_day"], row["stock"], row["suggested"]) == (28, 1.0, 12, 5)
    assert row["estimated_cost"] == 2.5

    # Well stocked and not selling: no suggestion.
    idle = _new_product(client, admin_headers, stock=100, low_stock_threshold=3)["id"]
    assert idle not in [r["product_id"] for r in data["products"]]

    csv_text = client.get("/api/reports/reorder.csv?days=28&cover_days=14", headers=admin_headers).text
    rows = list(csv.reader(io.StringIO(csv_text.lstrip("\ufeff"))))
    assert rows[0][6] == "order_quantity"
    assert any(r[6] == "5" and r[8] == "2.5" for r in rows[1:])
    assert rows[-1][0] == "TOTAL"
    assert client.get("/api/reports/reorder?days=0", headers=admin_headers).status_code == 422



def test_reorder_csv_neutralises_spreadsheet_formulas(client, admin_headers):
    _new_product(client, admin_headers, name="=HYPERLINK(\"x\")", stock=0, low_stock_threshold=2)
    csv_text = client.get("/api/reports/reorder.csv", headers=admin_headers).text
    names = [r[0] for r in csv.reader(io.StringIO(csv_text.lstrip("﻿")))]
    assert "'=HYPERLINK(\"x\")" in names
    assert not any(n.startswith("=") for n in names)


def test_sales_basis_counts_unpaid_credit_orders(client, admin_headers):
    """Top lists and sales figures count credit (unpaid) orders by default."""
    product = _new_product(client, admin_headers, price=50.0, stock=20, cost_price=10.0)
    buyer = f"credit_buyer_{uuid.uuid4().hex[:6]}"
    order = _buy(client, buyer, product["id"], 9)  # pending: on the tab, unpaid
    assert order["status"] == "pending"

    insights = client.get("/api/reports/customer-insights?limit=20", headers=admin_headers).json()
    assert insights["basis"] == "sales"
    assert buyer in [r["username"] for r in insights["today"]]
    top_today = next(r for r in insights["products_today"] if r["product"] == product["name"])
    assert top_today["quantity"] == 9
    paid_only = client.get("/api/reports/customer-insights?limit=20&basis=paid", headers=admin_headers).json()
    assert buyer not in [r["username"] for r in paid_only["today"]]

    top = client.get("/api/reports/top-products?limit=50", headers=admin_headers).json()
    assert product["name"] in [r["product"] for r in top]
    assert product["name"] not in [
        r["product"] for r in client.get("/api/reports/top-products?limit=50&basis=paid", headers=admin_headers).json()
    ]
    days = client.get("/api/reports/sales-by-day?days=1", headers=admin_headers).json()
    assert sum(d["revenue"] for d in days) >= 450.0
    margin = client.get("/api/reports/margins?period=today", headers=admin_headers).json()
    row = next(r for r in margin["products"] if r["product"] == product["name"])
    assert (row["quantity"], row["margin"]) == (9, 360.0)

    # A cancelled order is not a sale on either basis.
    client.patch(
        f"/api/orders/{order['id']}/status?new_status=cancelled&expected_status=pending",
        headers=admin_headers,
    )
    after = client.get("/api/reports/customer-insights?limit=20", headers=admin_headers).json()
    assert buyer not in [r["username"] for r in after["today"]]

    csv_rows = list(csv.DictReader(io.StringIO(
        client.get("/api/reports/export.csv", headers=admin_headers).text.lstrip("\ufeff"))))
    summary_rows = [x for x in csv_rows if x["section"] == "sales_summary"]
    assert summary_rows and all("incl. unpaid" in x["details"] for x in summary_rows)
    assert client.get("/api/reports/summary?basis=cash", headers=admin_headers).status_code == 422



# --------------------------------------------------------------------------- #
# Purchases, extra payments, the store balance and the payment info (1.6.0)
# --------------------------------------------------------------------------- #
def _balance(client, headers):
    r = client.get("/api/reports/balance", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_purchases_are_entered_edited_and_deleted(client, admin_headers):
    from timeutil import utcnow

    today = utcnow().date()
    before = _balance(client, admin_headers)["purchases_total"]

    r = client.post("/api/purchases", json={"amount": 120.5, "supplier": "Wholesaler", "note": "chips"}, headers=admin_headers)
    assert r.status_code == 201, r.text
    first = r.json()
    assert first["purchased_on"] == today.isoformat() and first["created_by"] == "admin"

    # A batch bought earlier is entered afterwards with its real date.
    old_day = (today - timedelta(days=40)).isoformat()
    old = client.post("/api/purchases", json={"amount": 80, "purchased_on": old_day}, headers=admin_headers).json()
    assert old["purchased_on"] == old_day
    assert _balance(client, admin_headers)["purchases_total"] == pytest.approx(before + 200.5)
    listed = [p["id"] for p in client.get("/api/purchases", headers=admin_headers).json()]
    assert listed.index(first["id"]) < listed.index(old["id"]), "newest purchase date first"

    # The value of an earlier batch can be corrected later.
    r = client.put(f"/api/purchases/{old['id']}", json={"amount": 95.25, "note": "invoice found"}, headers=admin_headers)
    assert r.status_code == 200 and r.json()["amount"] == 95.25 and r.json()["note"] == "invoice found"
    assert _balance(client, admin_headers)["purchases_total"] == pytest.approx(before + 215.75)

    assert client.delete(f"/api/purchases/{first['id']}", headers=admin_headers).status_code == 204
    assert client.delete(f"/api/purchases/{old['id']}", headers=admin_headers).status_code == 204
    assert client.delete(f"/api/purchases/{old['id']}", headers=admin_headers).status_code == 404
    assert _balance(client, admin_headers)["purchases_total"] == pytest.approx(before)

    actions = {e["action"] for e in client.get("/api/audit?action=purchase.", headers=admin_headers).json()}
    assert {"purchase.create", "purchase.update", "purchase.delete"} <= actions


def test_purchase_validation(client, admin_headers):
    from timeutil import utcnow

    for bad in ({"amount": 0}, {"amount": -5}, {"amount": 1e12}, {"amount": "abc"}, {}):
        assert client.post("/api/purchases", json=bad, headers=admin_headers).status_code == 422, bad
    future = (utcnow().date() + timedelta(days=5)).isoformat()
    assert client.post("/api/purchases", json={"amount": 5, "purchased_on": future}, headers=admin_headers).status_code == 422
    assert client.put("/api/purchases/999999", json={"amount": 5}, headers=admin_headers).status_code == 404
    p = client.post("/api/purchases", json={"amount": 5}, headers=admin_headers).json()
    assert client.put(f"/api/purchases/{p['id']}", json={"purchased_on": future}, headers=admin_headers).status_code == 422
    assert client.put(f"/api/purchases/{p['id']}", json={"amount": 0}, headers=admin_headers).status_code == 422
    client.delete(f"/api/purchases/{p['id']}", headers=admin_headers)
    assert client.get("/api/purchases").status_code == 401
    assert client.post("/api/purchases", json={"amount": 5}).status_code == 401


def test_balance_status_rounds_to_the_cent():
    from routers.reports import balance_status

    assert [balance_status(x) for x in (0, 0.004, -0.004, 0.01, -0.01, 120.0, -3.5)] == [
        "even", "even", "even", "plus", "minus", "plus", "minus",
    ]


def test_store_balance_is_paid_plus_extra_minus_purchases(client, admin_headers):
    start = _balance(client, admin_headers)
    product = _new_product(client, admin_headers, price=10.0, stock=30, cost_price=4.0)
    buyer = f"balance_{uuid.uuid4().hex[:6]}"
    order = _buy(client, buyer, product["id"], 3)  # 30.00 on credit
    after_sale = _balance(client, admin_headers)

    # Credit is not income until it is paid, but it shows as outstanding / projected.
    assert after_sale["balance"] == pytest.approx(start["balance"])
    assert after_sale["outstanding"] == pytest.approx(start["outstanding"] + 30)
    assert after_sale["projected_balance"] == pytest.approx(start["projected_balance"] + 30)
    assert after_sale["pending_orders"] == start["pending_orders"] + 1
    assert after_sale["settled"] is False

    purchase = client.post("/api/purchases", json={"amount": 100}, headers=admin_headers).json()
    after_purchase = _balance(client, admin_headers)
    assert after_purchase["balance"] == pytest.approx(start["balance"] - 100)
    assert after_purchase["projected_balance"] == pytest.approx(start["projected_balance"] + 30 - 100)

    # Marked paid -> it lands in the balance; the surplus is extra income.
    r = client.post(
        f"/api/customers/{buyer}/reset-payment",
        json={"extra_amount": 7.5, "note": "keep the change"},
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text
    assert (r.json()["settled"], r.json()["amount"], r.json()["extra"]) == (1, 30.0, 7.5)
    paid = _balance(client, admin_headers)
    assert paid["paid_total"] == pytest.approx(start["paid_total"] + 30)
    assert paid["extra_total"] == pytest.approx(start["extra_total"] + 7.5)
    assert paid["balance"] == pytest.approx(start["balance"] - 100 + 30 + 7.5)
    assert paid["outstanding"] == pytest.approx(start["outstanding"])
    assert paid["income_total"] == pytest.approx(paid["paid_total"] + paid["extra_total"])
    assert paid["projected_balance"] == pytest.approx(paid["balance"] + paid["outstanding"])
    assert paid["status"] in {"plus", "minus", "even"}

    # The extra payment is store income, never credit on the customer.
    lookup = client.get(f"/api/customers/{buyer}").json()
    assert lookup["balance"] == pytest.approx(0)
    assert lookup["total_paid"] == pytest.approx(30)
    assert lookup["stats"]["total_paid"] == pytest.approx(30)

    # Derived, not stored: paid -> pending takes it out of the balance again.
    client.patch(f"/api/orders/{order['id']}/status?new_status=pending", headers=admin_headers)
    back = _balance(client, admin_headers)
    assert back["paid_total"] == pytest.approx(start["paid_total"])
    assert back["balance"] == pytest.approx(start["balance"] - 100 + 7.5)
    # A cancelled order is no income and no debt.
    client.patch(f"/api/orders/{order['id']}/status?new_status=cancelled", headers=admin_headers)
    cancelled = _balance(client, admin_headers)
    assert cancelled["outstanding"] == pytest.approx(start["outstanding"])
    assert cancelled["balance"] == pytest.approx(start["balance"] - 100 + 7.5)

    # An earlier purchase can still be corrected: the balance follows.
    client.put(f"/api/purchases/{purchase['id']}", json={"amount": 60}, headers=admin_headers)
    assert _balance(client, admin_headers)["balance"] == pytest.approx(start["balance"] - 60 + 7.5)
    client.delete(f"/api/purchases/{purchase['id']}", headers=admin_headers)


def test_balance_reads_plus_minus_or_even_once_everything_is_paid(client, admin_headers):
    """With nothing outstanding, `status` is the final result of the store."""
    # Everybody pays: nothing is on credit any more.
    for c in client.get("/api/customers", headers=admin_headers).json():
        if c["balance"] > 0:
            client.post(f"/api/customers/{c['username']}/reset-payment", headers=admin_headers)
    settled = _balance(client, admin_headers)
    assert settled["settled"] is True and settled["pending_orders"] == 0 and settled["outstanding"] == 0
    assert settled["projected_balance"] == pytest.approx(settled["balance"])
    assert settled["projected_status"] == settled["status"]

    # Make sure there is money to spend, then spend exactly that: even.
    name = f"even_{uuid.uuid4().hex[:6]}"
    _buy(client, name, _new_product(client, admin_headers, price=1.0, stock=2)["id"], 1)
    extra = round(max(0.0, -settled["balance"]) + 100, 2)
    r = client.post(f"/api/customers/{name}/extra-payment", json={"amount": extra, "note": "top-up"}, headers=admin_headers)
    assert r.status_code == 201, r.text
    client.post(f"/api/customers/{name}/reset-payment", headers=admin_headers)
    money = _balance(client, admin_headers)["balance"]
    assert money > 0

    purchase = client.post("/api/purchases", json={"amount": money}, headers=admin_headers).json()
    even = _balance(client, admin_headers)
    assert (even["status"], even["balance"], even["settled"]) == ("even", 0, True)

    client.put(f"/api/purchases/{purchase['id']}", json={"amount": round(money + 5, 2)}, headers=admin_headers)
    minus = _balance(client, admin_headers)
    assert (minus["status"], minus["balance"]) == ("minus", -5)
    client.put(f"/api/purchases/{purchase['id']}", json={"amount": round(money - 5, 2)}, headers=admin_headers)
    plus = _balance(client, admin_headers)
    assert (plus["status"], plus["balance"]) == ("plus", 5)
    client.delete(f"/api/purchases/{purchase['id']}", headers=admin_headers)


def test_extra_payments_are_listed_validated_and_removable(client, admin_headers):
    name = f"extra_{uuid.uuid4().hex[:6]}"
    order = _buy(client, name, _new_product(client, admin_headers, price=3.0, stock=5)["id"], 1)
    assert client.post(f"/api/customers/{name}/extra-payment", json={"amount": 0}, headers=admin_headers).status_code == 422
    assert client.post(f"/api/customers/{name}/extra-payment", json={"amount": -2}, headers=admin_headers).status_code == 422
    assert client.post("/api/customers/nobody_here_x/extra-payment", json={"amount": 2}, headers=admin_headers).status_code == 404
    assert client.post(f"/api/customers/{name}/extra-payment", json={"amount": 2}).status_code == 401
    assert client.post(f"/api/customers/{name}/reset-payment", json={"extra_amount": -1}, headers=admin_headers).status_code == 422

    # reset-payment without a body (existing clients) and without an extra amount book no extra.
    r = client.post(f"/api/customers/{name}/reset-payment", headers=admin_headers)
    assert (r.json()["settled"], r.json()["extra"]) == (1, 0.0)
    assert order["total"] == 3.0
    extra_before = _balance(client, admin_headers)["extra_total"]

    # Paying more than owed with nothing owed is fine: it is booked as income all the same.
    r = client.post(f"/api/customers/{name}/extra-payment", json={"amount": 4.25, "note": "tip jar"}, headers=admin_headers)
    assert r.status_code == 201 and r.json()["username"] == name and r.json()["amount"] == 4.25
    entry = r.json()
    assert _balance(client, admin_headers)["extra_total"] == pytest.approx(extra_before + 4.25)
    listed = client.get("/api/extra-payments", headers=admin_headers).json()
    assert listed[0]["id"] == entry["id"] and listed[0]["note"] == "tip jar" and listed[0]["created_by"] == "admin"
    assert client.get("/api/extra-payments").status_code == 401

    # The customer's own figures never change.
    assert client.get(f"/api/customers/{name}").json()["balance"] == 0

    assert client.delete(f"/api/extra-payments/{entry['id']}", headers=admin_headers).status_code == 204
    assert client.delete(f"/api/extra-payments/{entry['id']}", headers=admin_headers).status_code == 404
    assert _balance(client, admin_headers)["extra_total"] == pytest.approx(extra_before)
    actions = {e["action"] for e in client.get("/api/audit?action=customer.extra", headers=admin_headers).json()}
    assert {"customer.extra_payment", "customer.extra_payment_delete"} <= actions


def test_extra_payments_cover_shrinkage(client, admin_headers):
    """Missing goods are already a lower balance; the extra income is shown against that loss."""
    start = _balance(client, admin_headers)
    pid = _new_product(client, admin_headers, stock=20, cost_price=3.0)["id"]
    _count(client, admin_headers, {"product_id": pid, "counted": 16, "expected_stock": 20})  # 4 missing = 12.00
    lost = _balance(client, admin_headers)
    assert lost["shrinkage_value"] == pytest.approx(start["shrinkage_value"] + 12.0)
    # Shrinkage is not subtracted from the balance a second time.
    assert lost["balance"] == pytest.approx(start["balance"])
    assert lost["shrinkage_covered"] == pytest.approx(min(lost["extra_total"], lost["shrinkage_value"]))
    assert lost["shrinkage_covered"] + lost["shrinkage_uncovered"] == pytest.approx(lost["shrinkage_value"])
    assert lost["extra_surplus"] == pytest.approx(max(0.0, lost["extra_total"] - lost["shrinkage_value"]))


def test_balance_in_summary_and_csv_export(client, admin_headers):
    summary = client.get("/api/reports/summary", headers=admin_headers).json()
    assert summary["store_balance"] == _balance(client, admin_headers)
    purchase = client.post("/api/purchases", json={"amount": 12.5, "supplier": "=SUM(A1)"}, headers=admin_headers).json()
    rows = list(csv.DictReader(io.StringIO(
        client.get("/api/reports/export.csv", headers=admin_headers).text.lstrip("﻿"))))
    records = {r["record"]: r for r in rows if r["section"] == "store_balance"}
    assert {"purchases", "paid_orders", "extra_payments", "balance", "outstanding", "projected_balance", "shrinkage_value"} <= set(records)
    exported = next(r for r in rows if r["section"] == "purchases" and r["id"] == str(purchase["id"]))
    assert exported["amount"] == "12.5" and exported["name"] == "'=SUM(A1)", "formulas are neutralised"
    client.delete(f"/api/purchases/{purchase['id']}", headers=admin_headers)


def _methods(*items):
    import json

    return json.dumps(list(items))


def test_payment_methods_are_validated_and_stored_canonically(client, admin_headers):
    import json

    ok = _methods(
        {"type": "bank", "label": "Bank transfer", "value": "SE12 3456 7890", "note": "Message: your username"},
        {"type": "phone", "label": "Swish", "value": "070-123 45 67"},
        {"type": "link", "label": "Pay online", "value": "https://pay.example.com/kiosk", "enabled": False},
        {"type": "text", "label": "Cash", "value": "Put it in the tin\nat the counter"},
    )
    r = client.put("/api/settings/payment_methods", json={"key": "payment_methods", "value": ok}, headers=admin_headers)
    assert r.status_code == 200, r.text
    stored = json.loads(client.get("/api/settings").json()["payment_methods"])
    assert [m["type"] for m in stored] == ["bank", "phone", "link", "text"]
    assert [m["enabled"] for m in stored] == [True, True, False, True]
    assert set(stored[0]) == {"type", "label", "value", "note", "image", "enabled"}

    bad = [
        "not json", '{"type": "bank"}', _methods("string"), _methods({"type": "crypto", "value": "x"}),
        _methods({"type": "bank", "label": "B"}),  # no value
        _methods({"type": "link", "label": "L", "value": "javascript:alert(1)"}),
        _methods({"type": "link", "label": "L", "value": "ftp://x.example"}),
        _methods({"type": "bank", "value": "x" * 301}),
        _methods({"type": "bank", "value": "ok", "enabled": "yes"}),
        _methods({"type": "bank", "value": "a\u0000b"}),
        _methods({"type": "qr", "label": "QR"}),  # no image uploaded
        _methods({"type": "qr", "image": "../../etc/passwd"}),
        _methods({"type": "qr", "image": "pay-" + "0" * 32 + ".png"}),  # looks right, was never uploaded
        _methods({"type": "qr", "image": "some-product-image.png"}),
        json.dumps([{"type": "text", "value": "x"}] * 11),
    ]
    for value in bad:
        r = client.put("/api/settings/payment_methods", json={"key": "payment_methods", "value": value}, headers=admin_headers)
        assert r.status_code == 422, value[:60]
    # A rejected save leaves the stored setting alone.
    assert len(json.loads(client.get("/api/settings").json()["payment_methods"])) == 4

    r = client.put("/api/settings/pay_instructions", json={"key": "pay_instructions", "value": "Pay within 14 days"}, headers=admin_headers)
    assert r.status_code == 200 and client.get("/api/settings").json()["pay_instructions"] == "Pay within 14 days"
    assert client.put("/api/settings/pay_instructions", json={"key": "pay_instructions", "value": "x" * 501}, headers=admin_headers).status_code == 422
    assert client.put("/api/settings/payment_methods", json={"key": "payment_methods", "value": ok}).status_code == 401

    audit = client.get("/api/audit?action=settings.update", headers=admin_headers).json()
    assert any(e["entity_id"] == "payment_methods" and "4 payment method(s), 3 shown" in e["details"] for e in audit)
    client.put("/api/settings/payment_methods", json={"key": "payment_methods", "value": "[]"}, headers=admin_headers)
    client.put("/api/settings/pay_instructions", json={"key": "pay_instructions", "value": ""}, headers=admin_headers)


def test_payment_qr_upload_is_served_and_cleaned_up(client, admin_headers):
    import json
    import re

    png = _sample_png()
    r = client.post("/api/settings/payment-qr", files={"file": ("qr.png", png, "image/png")}, headers=admin_headers)
    assert r.status_code == 200, r.text
    name = r.json()["image"]
    assert re.fullmatch(r"pay-[0-9a-f]{32}\.png", name) and r.json()["url"] == f"/api/images/{name}"
    assert client.get(r.json()["url"]).status_code == 200  # the kiosk can show it without logging in

    methods = _methods({"type": "qr", "label": "Swish QR", "value": "070-123 45 67", "image": name})
    assert client.put("/api/settings/payment_methods", json={"key": "payment_methods", "value": methods}, headers=admin_headers).status_code == 200
    assert json.loads(client.get("/api/settings").json()["payment_methods"])[0]["image"] == name

    # Replacing the QR code removes the old file; so does dropping the method.
    second = client.post("/api/settings/payment-qr", files={"file": ("qr2.png", png, "image/png")}, headers=admin_headers).json()["image"]
    assert second != name
    methods2 = _methods({"type": "qr", "label": "Swish QR", "image": second})
    client.put("/api/settings/payment_methods", json={"key": "payment_methods", "value": methods2}, headers=admin_headers)
    assert client.get(f"/api/images/{name}").status_code == 404
    assert client.get(f"/api/images/{second}").status_code == 200
    client.put("/api/settings/payment_methods", json={"key": "payment_methods", "value": "[]"}, headers=admin_headers)
    assert client.get(f"/api/images/{second}").status_code == 404

    for bad_file in (
        ("qr.png", b"", "image/png"),
        ("qr.png", b"not an image at all", "image/png"),
        ("qr.svg", b"<svg onload=alert(1)/>", "image/svg+xml"),
        ("qr.png", png, "image/jpeg"),
    ):
        r = client.post("/api/settings/payment-qr", files={"file": bad_file}, headers=admin_headers)
        assert r.status_code == 400, bad_file[0]
    too_big = png + b"\0" * (5 * 1024 * 1024)
    assert client.post("/api/settings/payment-qr", files={"file": ("big.png", too_big, "image/png")}, headers=admin_headers).status_code == 413
    assert client.post("/api/settings/payment-qr", files={"file": ("qr.png", png, "image/png")}).status_code == 401


# --------------------------------------------------------------------------- #
# Regressions
# --------------------------------------------------------------------------- #
def test_parallel_wrong_pins_are_all_counted(client, products):
    """Guesses sent at the same time must not share one attempt."""
    from concurrent.futures import ThreadPoolExecutor

    _pin_customer(client, products, "pin_racer")
    client.post("/api/customers/pin_racer/pin", json={"pin": "2468"})

    def guess(n):
        return client.get(
            "/api/customers/pin_racer", headers={"X-Customer-PIN": f"{n:04d}"}
        ).status_code

    with ThreadPoolExecutor(12) as pool:
        codes = list(pool.map(guess, range(12)))
    assert codes.count(403) == 5 and codes.count(429) == 7


def test_cancelled_orders_do_not_count_as_spending(client, products, admin_headers):
    def buy(product, quantity):
        r = client.post(
            "/api/orders",
            json={"customer_username": "canceller", "items": [{"product_id": product["id"], "quantity": quantity}]},
        )
        assert r.status_code == 201
        return r.json()

    kept = buy(products[7], 1)
    dropped = buy(products[6], 3)
    r = client.patch(f"/api/orders/{dropped['id']}/status?new_status=cancelled", headers=admin_headers)
    assert r.status_code == 200
    stats = client.get("/api/customers/canceller").json()["stats"]
    assert (stats["orders"], stats["pending_orders"], stats["cancelled_orders"]) == (2, 1, 1)
    assert stats["total_spent"] == stats["avg_order"] == pytest.approx(kept["total"])
    assert stats["items_bought"] == 1
    assert stats["top_item"] == products[7]["name"]
    assert [(m["orders"], m["spent"]) for m in stats["orders_per_month"]] == [(1, kept["total"])]
    assert sum(d["orders"] for d in stats["orders_by_weekday"]) == 1


def test_renaming_a_category_to_an_existing_name_is_refused(client, admin_headers):
    first = client.post("/api/categories", json={"name": "Rename A"}, headers=admin_headers).json()
    client.post("/api/categories", json={"name": "Rename B"}, headers=admin_headers)
    url = f"/api/categories/{first['id']}"
    r = client.put(url, json={"name": "Rename B"}, headers=admin_headers)
    assert r.status_code == 400 and "already exists" in r.json()["detail"]
    assert client.put(url, json={"name": "Rename A", "sort_order": 3}, headers=admin_headers).status_code == 200
    assert client.put(url, json={"name": None}, headers=admin_headers).status_code == 422


def test_product_fields_that_need_a_value_cannot_be_null(client, products, admin_headers):
    url = f"/api/products/{products[0]['id']}"
    for field in ("name", "price", "is_active", "low_stock_threshold"):
        assert client.put(url, json={field: None}, headers=admin_headers).status_code == 422
    assert client.put(url, json={"cost_price": None}, headers=admin_headers).status_code == 200


def test_admin_cannot_deactivate_themselves(client, admin_headers):
    me = client.get("/api/auth/me", headers=admin_headers).json()
    r = client.put(f"/api/users/{me['id']}", json={"is_active": False}, headers=admin_headers)
    assert r.status_code == 400
    assert client.get("/api/auth/me", headers=admin_headers).status_code == 200


def test_new_product_does_not_inherit_a_deleted_ones_history(client, admin_headers):
    def create(name):
        r = client.post("/api/products", json={"name": name, "price": 1, "stock": 1}, headers=admin_headers)
        assert r.status_code == 201
        return r.json()["id"]

    old = create("Short-lived")
    client.post(f"/api/products/{old}/restock", json={"quantity": 5}, headers=admin_headers)
    client.post(
        "/api/inventory/counts",
        json={"items": [{"product_id": old, "counted": 4, "expected_stock": 6}]},
        headers=admin_headers,
    )
    assert client.delete(f"/api/products/{old}", headers=admin_headers).status_code == 204
    new = create("Successor")
    try:
        assert client.get(f"/api/products/{new}/restocks", headers=admin_headers).json() == []
        history = client.get("/api/restocks", headers=admin_headers).json()
        assert [r["product_id"] for r in history if r["product_name"] == "Short-lived"] == [None]
    finally:
        client.delete(f"/api/products/{new}", headers=admin_headers)


def test_report_ranges_are_bounded(client, admin_headers):
    assert client.get("/api/reports/sales-by-day?days=99999999999", headers=admin_headers).status_code == 422
    assert client.get("/api/reports/top-products?limit=0", headers=admin_headers).status_code == 422


def test_customer_calendar_uses_browser_zone(client, products, admin_headers):
    from datetime import datetime

    from database import SessionLocal
    from models import Order

    order = client.post(
        "/api/orders",
        json={"customer_username": "localcalendar", "items": [{"product_id": products[0]["id"], "quantity": 1}]},
    ).json()
    with SessionLocal() as db:
        db.get(Order, order["id"]).created_at = datetime(2026, 6, 30, 22, 30)
        db.commit()

    url = "/api/customers/localcalendar"
    headers = {"X-Time-Zone": "Europe/Stockholm"}
    stats = client.get(url, headers=headers).json()["stats"]
    assert stats["orders_per_month"][0]["month"] == "2026-07"
    assert stats["busiest_day"] == "Wed"
    customers = client.get("/api/customers", headers={**admin_headers, **headers}).json()
    assert next(c["stats"] for c in customers if c["username"] == "localcalendar") == stats
    for extra in ({}, {"X-Time-Zone": "Not/AZone"}):
        utc_stats = client.get(url, headers=extra).json()["stats"]
        assert utc_stats["orders_per_month"][0]["month"] == "2026-06"
        assert utc_stats["busiest_day"] == "Tue"
