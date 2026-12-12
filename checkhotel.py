import os
import sys
import requests
from dotenv import load_dotenv

load_dotenv("important.env")

BASE = "http://127.0.0.1:8000"
ADMIN_PASS = os.getenv("Admin_pass")
SERVICE_PASS = os.getenv("Service_pass")

if not ADMIN_PASS or not SERVICE_PASS:
    print("ERROR: Admin_pass or Service_pass missing in important.env")
    sys.exit(1)

passed = 0
failed = 0


def check(name, response, expected_status, test=None):
    """PASS if the status code matches and (when given) test(body) is True."""
    global passed, failed
    ok = response.status_code == expected_status
    if ok and test is not None:
        try:
            ok = bool(test(response.json()))
        except Exception:
            ok = False
    if ok:
        passed += 1
        print("PASS  " + name)
    else:
        failed += 1
        print(
            "FAIL  " + name
            + "  (got " + str(response.status_code)
            + ", expected " + str(expected_status) + ")  "
            + response.text[:120]
        )


def field(response, key, default="missing"):
    try:
        return response.json().get(key, default)
    except Exception:
        return default


# Header-based roles (prebook.py and routers/stays.py)
USER_H = {"X-Role": "user"}
SERVICE_H = {"X-Role": "service"}
ADMIN_H = {"X-Role": "admin"}

# HTTP Basic roles (services.py, revenue.py, and stays.py payment routes)
ADMIN_AUTH = ("Admin", ADMIN_PASS)
SERVICE_AUTH = ("Service", SERVICE_PASS)
ALICE_AUTH = ("alice", "pass12")
BOB_AUTH = ("bob", "pass34")

# Stay windows (valid for running on 2026-12-11 through 2026-12-15)
ALICE_BOOK = {
    "user_id": "1",
    "room_type": "standard",
    "check_in": "2026-12-11",   # Fri (weekend)
    "check_out": "2026-12-16",  # Wed (5 nights, 2 weekend nights)
}
BOB_BOOK = {
    "user_id": "2",
    "room_type": "Deluxe",      # tests case-insensitive match -> saved as "deluxe"
    "check_in": "2026-12-21",   # Mon (future stay)
    "check_out": "2026-12-23",  # Wed (2 nights, 0 weekend nights)
}

# ---- 1. Server, menu, and pricing quotes (200, 400, 422) ----
check("home route", requests.get(BASE + "/"), 200,
      lambda d: d.get("OUR FIRST PROJECT ") == "HOTEL OS")
check("health check", requests.get(BASE + "/health"), 200,
      lambda d: d == {"status": "ok"})
check("service menu has 6 items", requests.get(BASE + "/api/services/menu"), 200,
      lambda d: d["currency"] == "INR" and len(d["items"]) == 6 and d["cleaning_price_paise"] == 0)
check("quote standard Dec 11-16 = 15120.0",
      requests.get(BASE + "/pricing/quote", params={
          "room_type": "standard", "check_in": "2026-12-11", "check_out": "2026-12-16"
      }),
      200,
      lambda d: d["nights"] == 5 and len(d["weekend_nights"]) == 2
                and d["gst_amount"] == 1620.0 and d["total_price"] == 15120.0)
check("quote rejects invalid room type",
      requests.get(BASE + "/pricing/quote", params={
          "room_type": "penthouse", "check_in": "2026-12-11", "check_out": "2026-12-16"
      }), 400)
check("quote rejects check_out <= check_in",
      requests.get(BASE + "/pricing/quote", params={
          "room_type": "standard", "check_in": "2026-12-16", "check_out": "2026-12-16"
      }), 400)
check("quote rejects missing query param",
      requests.get(BASE + "/pricing/quote", params={"room_type": "standard"}), 422)

# ---- 2. Registration and login (200, 201, 401, 403, 409, 422) ----
check("register alice via prebook",
      requests.post(BASE + "/api/prebook/register", json={"username": "alice", "password": "pass12"}),
      201, lambda d: d["user_id"] == 1 and d["username"] == "alice" and "password" not in d)
check("duplicate username alice rejected",
      requests.post(BASE + "/api/prebook/register", json={"username": "alice", "password": "pass12"}), 409)
check("short username rejected",
      requests.post(BASE + "/api/prebook/register", json={"username": "a", "password": "pass12"}), 422)
check("register bob via prebook",
      requests.post(BASE + "/api/prebook/register", json={"username": "bob", "password": "pass34"}),
      201, lambda d: d["user_id"] == 2 and d["username"] == "bob")
check("login alice valid",
      requests.post(BASE + "/api/prebook/login", json={"username": "alice", "password": "pass12"}),
      200, lambda d: d["user_id"] == 1 and d["username"] == "alice")
check("login alice wrong password",
      requests.post(BASE + "/api/prebook/login", json={"username": "alice", "password": "wrong"}), 401)
check("signup temp user via main.py",
      requests.post(BASE + "/signup/", json={"username": "temp", "password": "pass99"}),
      201, lambda d: d == "success")
check("staff login admin valid",
      requests.post(BASE + "/staff_login", json={"x_role": "admin", "password": ADMIN_PASS}),
      200, lambda d: d == "success")
check("staff login admin wrong password",
      requests.post(BASE + "/staff_login", json={"x_role": "admin", "password": "wrong"}), 403)

# ---- 3. Prebooking and listing bookings (200, 201, 400, 403, 404, 422) ----
check("prebook without X-Role header",
      requests.post(BASE + "/api/bookings/prebook", json=ALICE_BOOK), 422)
check("prebook as service role refused",
      requests.post(BASE + "/api/bookings/prebook", json=ALICE_BOOK, headers=SERVICE_H), 403)
check("prebook unknown room type",
      requests.post(BASE + "/api/bookings/prebook",
                    json={**ALICE_BOOK, "room_type": "penthouse"}, headers=USER_H), 404)
check("prebook bad date format",
      requests.post(BASE + "/api/bookings/prebook",
                    json={**ALICE_BOOK, "check_in": "11-12-2026"}, headers=USER_H), 400)

r_alice = requests.post(BASE + "/api/bookings/prebook", json=ALICE_BOOK, headers=USER_H)
check("prebook alice standard -> room 7001, total 15120.0", r_alice, 201,
      lambda d: d["room_id"] == 7001 and d["room_type"] == "standard"
                and d["total_price"] == 15120.0 and d["reservation_status"] == "Prebooked")
res_alice = field(r_alice, "reservation_id")

r_bob = requests.post(BASE + "/api/bookings/prebook", json=BOB_BOOK, headers=USER_H)
check("prebook bob Deluxe -> room 5001, total 8960.0", r_bob, 201,
      lambda d: d["room_id"] == 5001 and d["room_type"] == "deluxe"
                and d["total_price"] == 8960.0 and d["advance_paid"] == 0.0)
res_bob = field(r_bob, "reservation_id")

check("list all bookings as user refused",
      requests.get(BASE + "/api/bookings", headers=USER_H), 403)
check("list all bookings as admin shows exactly 2",
      requests.get(BASE + "/api/bookings", headers=ADMIN_H), 200,
      lambda d: len(d) == 2)
check("filter bookings by room_id=5001 returns bob",
      requests.get(BASE + "/api/bookings", params={"room_id": 5001}, headers=ADMIN_H), 200,
      lambda d: len(d) == 1 and d[0]["user_id"] == "2")

# ---- 4. Check-in rules (200, 403, 404, 409) ----
check("service request refused before check-in",
      requests.post(BASE + "/api/services/requests", auth=ALICE_AUTH, json={
          "category": "food", "reservation_id": res_alice,
          "items": [{"item_id": "veg_thali", "quantity": 1}]
      }), 409)
check("early check-in refused for future booking (bob)",
      requests.post(f"{BASE}/api/bookings/{res_bob}/check-in",
                    json={"user_id": "2"}, headers=SERVICE_H), 409)
check("check-in as user role refused",
      requests.post(f"{BASE}/api/bookings/{res_alice}/check-in",
                    json={"user_id": "1"}, headers=USER_H), 403)
check("check-in nonexistent reservation",
      requests.post(BASE + "/api/bookings/no-such-id/check-in",
                    json={"user_id": "1"}, headers=SERVICE_H), 404)
check("check-in wrong user_id refused",
      requests.post(f"{BASE}/api/bookings/{res_alice}/check-in",
                    json={"user_id": "2"}, headers=SERVICE_H), 403)
check("check-in alice succeeds",
      requests.post(f"{BASE}/api/bookings/{res_alice}/check-in",
                    json={"user_id": "1"}, headers=SERVICE_H),
      200, lambda d: d["status"] == "checked_in" and d["room_id"] == 7001)
check("double check-in alice refused",
      requests.post(f"{BASE}/api/bookings/{res_alice}/check-in",
                    json={"user_id": "1"}, headers=SERVICE_H), 409)
check("GET bookings?status=checked_in shows alice",
      requests.get(BASE + "/api/bookings", params={"status": "checked_in"}, headers=ADMIN_H),
      200, lambda d: len(d) == 1 and d[0]["room_id"] == 7001)

# ---- 5. Room services workflow (200, 201, 400, 401, 403, 409, 422) ----
check("place service request without auth",
      requests.post(BASE + "/api/services/requests", json={
          "category": "cleaning", "reservation_id": res_alice
      }), 401)
check("bob cannot order service for alice's reservation",
      requests.post(BASE + "/api/services/requests", auth=BOB_AUTH, json={
          "category": "cleaning", "reservation_id": res_alice
      }), 403)
check("service order with quantity 0 rejected",
      requests.post(BASE + "/api/services/requests", auth=ALICE_AUTH, json={
          "category": "food", "reservation_id": res_alice,
          "items": [{"item_id": "veg_thali", "quantity": 0}]
      }), 422)
check("beverage item under food category rejected",
      requests.post(BASE + "/api/services/requests", auth=ALICE_AUTH, json={
          "category": "food", "reservation_id": res_alice,
          "items": [{"item_id": "coffee", "quantity": 1}]
      }), 400)

r_svc = requests.post(BASE + "/api/services/requests", auth=ALICE_AUTH, json={
    "category": "food",
    "reservation_id": res_alice,
    "items": [{"item_id": "veg_thali", "quantity": 2}],
    "notes": "less spicy",
})
check("alice orders 2 veg_thali = 44000 paise", r_svc, 201,
      lambda d: d["amount_paise"] == 44000 and d["status"] == "pending" and d["room_id"] == 7001)
svc_id = field(r_svc, "service_id")

check("bob sees empty service request list",
      requests.get(BASE + "/api/services/requests", auth=BOB_AUTH), 200,
      lambda d: d == [])
check("alice sees her 1 pending service request",
      requests.get(BASE + "/api/services/requests", auth=ALICE_AUTH), 200,
      lambda d: len(d) == 1 and d[0]["amount_paise"] == 44000)
check("guest cannot change service status",
      requests.patch(f"{BASE}/api/services/requests/{svc_id}/status",
                     auth=ALICE_AUTH, json={"status": "in_progress"}), 403)
check("cannot skip pending -> completed",
      requests.patch(f"{BASE}/api/services/requests/{svc_id}/status",
                     auth=SERVICE_AUTH, json={"status": "completed"}), 409)
check("service marks order in_progress",
      requests.patch(f"{BASE}/api/services/requests/{svc_id}/status",
                     auth=SERVICE_AUTH, json={"status": "in_progress"}),
      200, lambda d: d["status"] == "in_progress")
check("service marks order completed",
      requests.patch(f"{BASE}/api/services/requests/{svc_id}/status",
                     auth=SERVICE_AUTH, json={"status": "completed"}),
      200, lambda d: d["status"] == "completed")

# ---- 6. Billing, payments, and revenue report (200, 403, 409, 422) ----
check("revenue summary forbidden for service role",
      requests.get(BASE + "/api/revenue/summary", auth=SERVICE_AUTH), 403)
check("revenue summary before payments (incomplete, exact charges)",
      requests.get(BASE + "/api/revenue/summary", auth=ADMIN_AUTH), 200,
      lambda d: d["report_complete"] is False
                and d["room_charges_paise"] == 2408000
                and d["completed_service_charges_paise"] == 44000
                and d["total_collected_paise"] is None)
check("alice bill split and totals match hand math",
      requests.get(f"{BASE}/api/bookings/{res_alice}/bill", auth=ADMIN_AUTH), 200,
      lambda d: d["room_total_paise"] == 1512000
                and d["checkin_30_percent_paise"] == 453600
                and d["checkout_70_percent_paise"] == 1058400
                and d["completed_service_charges_paise"] == 44000
                and d["room_total_rupees"] == "15120.00")
check("payment requires confirmed=true",
      requests.put(f"{BASE}/api/bookings/{res_alice}/payments", auth=ADMIN_AUTH,
                   json={"room_paid_paise": 1512000, "service_paid_paise": 44000, "confirmed": False}), 422)
check("payment over room total rejected",
      requests.put(f"{BASE}/api/bookings/{res_alice}/payments", auth=ADMIN_AUTH,
                   json={"room_paid_paise": 1512001, "service_paid_paise": 0, "confirmed": True}), 409)
check("record alice full payment (15120.00 + 440.00)",
      requests.put(f"{BASE}/api/bookings/{res_alice}/payments", auth=ADMIN_AUTH,
                   json={"room_paid_paise": 1512000, "service_paid_paise": 44000, "confirmed": True}),
      200, lambda d: d["payments_complete"] is True and d["remaining_balance_paise"] == 0)
check("repeat alice payment is idempotent",
      requests.put(f"{BASE}/api/bookings/{res_alice}/payments", auth=ADMIN_AUTH,
                   json={"room_paid_paise": 1512000, "service_paid_paise": 44000, "confirmed": True}),
      200, lambda d: d["message"] == "Payment totals already recorded")
check("decreasing recorded payment rejected",
      requests.put(f"{BASE}/api/bookings/{res_alice}/payments", auth=ADMIN_AUTH,
                   json={"room_paid_paise": 100000, "service_paid_paise": 44000, "confirmed": True}), 409)
check("record bob 30% advance (2688.00 room, 0.00 service)",
      requests.put(f"{BASE}/api/bookings/{res_bob}/payments", auth=ADMIN_AUTH,
                   json={"room_paid_paise": 268800, "service_paid_paise": 0, "confirmed": True}),
      200, lambda d: d["payments_complete"] is True and d["remaining_balance_rupees"] == "6272.00")
check("revenue summary after payments (complete, exact totals)",
      requests.get(BASE + "/api/revenue/summary", auth=ADMIN_AUTH), 200,
      lambda d: d["report_complete"] is True
                and d["room_collected_paise"] == 1780800
                and d["service_collected_paise"] == 44000
                and d["total_collected_rupees"] == "18248.00"
                and d["outstanding_balance_rupees"] == "6272.00"
                and d["credit_paise"] == 0)

# ---- 7. Check-out and customer summary (200, 404, 409) ----
check("check-out alice succeeds -> room cleaning",
      requests.post(f"{BASE}/api/bookings/{res_alice}/check-out",
                    json={"user_id": "1"}, headers=SERVICE_H),
      200, lambda d: d["status"] == "checked_out" and d["room_status"] == "cleaning")
check("GET bookings?room_id=7001 confirms checked_out saved",
      requests.get(BASE + "/api/bookings", params={"room_id": 7001}, headers=ADMIN_H),
      200, lambda d: len(d) == 1 and d[0]["status"] == "checked_out")
check("service request refused after check-out",
      requests.post(BASE + "/api/services/requests", auth=ALICE_AUTH, json={
          "category": "cleaning", "reservation_id": res_alice
      }), 409)
check("customer summary by username (alice)",
      requests.get(BASE + "/customers/id/alice"), 200,
      lambda d: d["user_id"] == 1 and d["rooms_booked"] == 1
                and d["total_bill"] == 15120.0 and d["days_stayed"] == 5)
check("customer summary by id (1)",
      requests.get(BASE + "/customers/search/1"), 200,
      lambda d: d["username"] == "alice" and d["rooms_booked"] == 1)
check("customer summary missing user returns 404",
      requests.get(BASE + "/customers/id/nobody"), 404)

# ---- 8. Prebook business rules: back-to-back & sold-out 409 ----
check("back-to-back booking Dec 16-17 reuses room 7001",
      requests.post(BASE + "/api/bookings/prebook", headers=USER_H, json={
          "user_id": "1", "room_type": "standard",
          "check_in": "2026-12-16", "check_out": "2026-12-17",
      }),
      201, lambda d: d["room_id"] == 7001)

suite_ids = []
for _ in range(10):
    r = requests.post(BASE + "/api/bookings/prebook", headers=USER_H, json={
        "user_id": "1", "room_type": "suite",
        "check_in": "2026-12-25", "check_out": "2026-12-26",
    })
    if r.status_code == 201:
        suite_ids.append(field(r, "room_id"))

check("auto-assign fills all 10 suite rooms (6001..6010)",
      requests.get(BASE + "/api/bookings", headers=ADMIN_H), 200,
      lambda d: suite_ids == list(range(6001, 6011)))
check("11th overlapping suite rejected (sold out)",
      requests.post(BASE + "/api/bookings/prebook", headers=USER_H, json={
          "user_id": "1", "room_type": "suite",
          "check_in": "2026-12-25", "check_out": "2026-12-26",
      }), 409)

# ---- 9. Delete user (204, 403, 404) — needs bare `return` fix in main.py ----
check("delete temp with wrong password refused",
      requests.delete(BASE + "/customer/delete/temp/wrongpw"), 403)
check("delete nonexistent user returns 404",
      requests.delete(BASE + "/customer/delete/ghost/pass99"), 404)
check("delete temp user returns 204",
      requests.delete(BASE + "/customer/delete/temp/pass99"), 204)
check("deleted temp user is gone (404)",
      requests.get(BASE + "/customers/id/temp"), 404)
check("POST /users as admin",
      requests.post(BASE + "/users", json={"x_role": "admin", "password": ADMIN_PASS}), 200)
check("POST /rooms as admin",
      requests.post(BASE + "/rooms", json={"x_role": "admin", "password": ADMIN_PASS}), 200)
check("main.py /login wrong password returns 401",
      requests.post(BASE + "/login", json={"username": "alice", "password": "wrong"}), 401)

print("\nPassed: " + str(passed) + "   Failed: " + str(failed))
sys.exit(1 if failed > 0 else 0)