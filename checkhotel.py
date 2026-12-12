import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / "important.env")

BASE = "http://127.0.0.1:8000"
ADMIN_PASS = os.getenv("Admin_pass")
SERVICE_PASS = os.getenv("Service_pass")

if not ADMIN_PASS or not SERVICE_PASS:
    print("ERROR: Admin_pass or Service_pass missing in important.env")
    sys.exit(1)

passed = 0
failed = 0


def check(name, response, expected_status, test=None):
    """PASS if the status code matches and, when given, test(reply_json) is True."""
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
            + response.text[:140]
        )


def field(response, key, default="missing"):
    try:
        return response.json().get(key, default)
    except Exception:
        return default


# Fail fast with a clear message if uvicorn is not running
try:
    requests.get(BASE + "/health", timeout=3)
except requests.ConnectionError:
    print("ERROR: Could not connect to " + BASE)
    print("Start the server in Terminal 1 from the HotelOS folder: uvicorn main:app")
    sys.exit(1)

# Header-based roles (prebook.py and routers/stays.py)
USER_H = {"X-Role": "user"}
CUSTOMER_H = {"X-Role": "customer"}
SERVICE_H = {"X-Role": "service"}
ADMIN_H = {"X-Role": "admin"}

# HTTP Basic credentials (services.py and revenue.py)
ADMIN_AUTH = ("Admin", ADMIN_PASS)
SERVICE_AUTH = ("Service", SERVICE_PASS)
ALICE_AUTH = ("alice", "pass12")
BOB_AUTH = ("bob", "pass34")

# Stay windows (valid for check-in on 2026-12-11 through 2026-12-15)
ALICE_BOOK = {
    "user_id": "1",
    "room_type": "standard",
    "check_in": "2026-12-11",   # Fri (weekend)
    "check_out": "2026-12-16",  # Wed -> 5 nights, 2 weekend nights (Fri 11, Sat 12)
}
BOB_BOOK = {
    "user_id": "2",
    "room_type": "Deluxe",      # case-insensitive input -> saved as "deluxe"
    "check_in": "2026-12-21",   # Mon (future booking)
    "check_out": "2026-12-23",  # Wed -> 2 nights, 0 weekend nights
}

# ---- 1. Server health, rooms lookup, menu, and pricing (200, 400, 404, 422) ----
check("home route", requests.get(BASE + "/"), 200,
      lambda d: d.get("OUR FIRST PROJECT ") == "HOTEL OS")
check("health check", requests.get(BASE + "/health"), 200,
      lambda d: d == {"status": "ok"})
check("available standard rooms: 10 on clean start",
      requests.get(BASE + "/rooms/standard"), 200,
      lambda d: len(d) == 10 and d[0]["room_id"] == 7001)
check("available rooms rejects invalid type",
      requests.get(BASE + "/rooms/penthouse"), 404)
check("service menu has 6 items and free cleaning",
      requests.get(BASE + "/api/services/menu"), 200,
      lambda d: d["currency"] == "INR" and len(d["items"]) == 6 and d["cleaning_price_paise"] == 0)
check("quote standard Dec 11-16 = 15120.0",
      requests.get(BASE + "/pricing/quote", params={
          "room_type": "standard", "check_in": "2026-12-11", "check_out": "2026-12-16"
      }),
      200,
      lambda d: d["nights"] == 5
                and d["weekend_nights"] == ["2026-12-11", "2026-12-12"]
                and d["occupancy_multiplier"] == 1.0
                and d["gst_amount"] == 1620.0
                and d["total_price"] == 15120.0)
check("quote deluxe Dec 21-23 = 8960.0",
      requests.get(BASE + "/pricing/quote", params={
          "room_type": "Deluxe", "check_in": "2026-12-21", "check_out": "2026-12-23"
      }),
      200,
      lambda d: d["nights"] == 2
                and d["weekend_nights"] == []
                and d["gst_amount"] == 960.0
                and d["total_price"] == 8960.0)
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

# ---- 2. Accounts, login, and staff endpoints (200, 201, 400, 401, 403, 404, 409, 422) ----
check("register alice via prebook",
      requests.post(BASE + "/api/prebook/register", json={"username": "alice", "password": "pass12"}),
      201, lambda d: d["user_id"] == 1 and d["username"] == "alice" and "password" not in d)
check("duplicate username alice rejected (prebook)",
      requests.post(BASE + "/api/prebook/register", json={"username": "alice", "password": "pass12"}), 409)
check("short username rejected",
      requests.post(BASE + "/api/prebook/register", json={"username": "a", "password": "pass12"}), 422)
check("register bob via prebook",
      requests.post(BASE + "/api/prebook/register", json={"username": "bob", "password": "pass34"}),
      201, lambda d: d["user_id"] == 2 and d["username"] == "bob")
check("prebook login alice valid",
      requests.post(BASE + "/api/prebook/login", json={"username": "alice", "password": "pass12"}),
      200, lambda d: d["user_id"] == 1 and d["username"] == "alice")
check("prebook login alice wrong password",
      requests.post(BASE + "/api/prebook/login", json={"username": "alice", "password": "wrong"}), 401)
check("signup reserved username admin rejected",
      requests.post(BASE + "/signup/", json={"username": "admin", "password": "pass99"}), 400)
check("signup temp user via main.py",
      requests.post(BASE + "/signup/", json={"username": "temp", "password": "pass99"}),
      201, lambda d: d == "success")
check("duplicate signup temp rejected (main.py)",
      requests.post(BASE + "/signup/", json={"username": "temp", "password": "pass99"}), 409)
check("main.py login alice valid",
      requests.post(BASE + "/login", json={"username": "alice", "password": "pass12"}),
      200, lambda d: d == "login successful")
check("main.py login alice wrong password returns 401",
      requests.post(BASE + "/login", json={"username": "alice", "password": "wrong"}), 401)
check("main.py login nonexistent user returns 404",
      requests.post(BASE + "/login", json={"username": "ghost", "password": "pass12"}), 404)
check("staff login admin valid",
      requests.post(BASE + "/staff_login", json={"x_role": "admin", "password": ADMIN_PASS}),
      200, lambda d: d == "success")
check("staff login service valid",
      requests.post(BASE + "/staff_login", json={"x_role": "service", "password": SERVICE_PASS}),
      200, lambda d: d == "success")
check("staff login wrong password refused",
      requests.post(BASE + "/staff_login", json={"x_role": "admin", "password": "wrong"}), 403)
check("POST /users forbidden for service role",
      requests.post(BASE + "/users", json={"x_role": "service", "password": SERVICE_PASS}), 403)
check("POST /users as admin returns 3 users",
      requests.post(BASE + "/users", json={"x_role": "admin", "password": ADMIN_PASS}),
      200, lambda d: len(d) == 3 and [u["username"] for u in d] == ["alice", "bob", "temp"])
check("POST /rooms forbidden for service role",
      requests.post(BASE + "/rooms", json={"x_role": "service", "password": SERVICE_PASS}), 403)
check("POST /rooms as admin returns 3 categories",
      requests.post(BASE + "/rooms", json={"x_role": "admin", "password": ADMIN_PASS}),
      200, lambda d: len(d) == 3)

# ---- 3. Prebooking and listing bookings (200, 201, 400, 403, 404, 422) ----
check("prebook without X-Role header",
      requests.post(BASE + "/api/bookings/prebook", json=ALICE_BOOK), 422)
check("prebook as service role refused",
      requests.post(BASE + "/api/bookings/prebook", json=ALICE_BOOK, headers=SERVICE_H), 403)
check("prebook as unsupported customer role refused",
      requests.post(BASE + "/api/bookings/prebook", json=ALICE_BOOK, headers=CUSTOMER_H), 403)
check("prebook unknown room type",
      requests.post(BASE + "/api/bookings/prebook",
                    json={**ALICE_BOOK, "room_type": "penthouse"}, headers=USER_H), 404)
check("prebook bad date format",
      requests.post(BASE + "/api/bookings/prebook",
                    json={**ALICE_BOOK, "check_in": "11-12-2026"}, headers=USER_H), 400)
check("prebook check_out before check_in",
      requests.post(BASE + "/api/bookings/prebook",
                    json={**ALICE_BOOK, "check_out": "2026-12-10"}, headers=USER_H), 400)

r_alice = requests.post(BASE + "/api/bookings/prebook", json=ALICE_BOOK, headers=USER_H)
check("prebook alice standard -> room 7001, total 15120.0", r_alice, 201,
      lambda d: d["room_id"] == 7001
                and d["room_type"] == "standard"
                and d["total_price"] == 15120.0
                and d["advance_paid"] == 0.0
                and d["reservation_status"] == "Prebooked")
res_alice = field(r_alice, "reservation_id")

r_bob = requests.post(BASE + "/api/bookings/prebook", json=BOB_BOOK, headers=USER_H)
check("prebook bob Deluxe -> room 5001, total 8960.0", r_bob, 201,
      lambda d: d["room_id"] == 5001
                and d["room_type"] == "deluxe"
                and d["total_price"] == 8960.0
                and d["advance_paid"] == 0.0)
res_bob = field(r_bob, "reservation_id")

check("list all bookings as user refused",
      requests.get(BASE + "/api/bookings", headers=USER_H), 403)
check("list all bookings as service refused",
      requests.get(BASE + "/api/bookings", headers=SERVICE_H), 403)
check("list all bookings as admin shows 2",
      requests.get(BASE + "/api/bookings", headers=ADMIN_H), 200,
      lambda d: len(d) == 2)
check("filter bookings by room_id=5001 returns bob",
      requests.get(BASE + "/api/bookings", params={"room_id": 5001}, headers=ADMIN_H), 200,
      lambda d: len(d) == 1 and d[0]["user_id"] == "2")

# ---- 4. Check-in rules and room state verification (200, 403, 404, 409, 422) ----
check("service request refused before check-in",
      requests.post(BASE + "/api/services/requests", auth=ALICE_AUTH, json={
          "category": "food",
          "reservation_id": res_alice,
          "items": [{"item_id": "veg_thali", "quantity": 1}],
      }), 409)
check("check-in without X-Role header",
      requests.post(f"{BASE}/api/bookings/{res_alice}/check-in", json={"user_id": "1"}), 422)
check("early check-in refused for future booking (bob)",
      requests.post(f"{BASE}/api/bookings/{res_bob}/check-in",
                    json={"user_id": "2"}, headers=SERVICE_H), 409)
check("refused early check-in left all 10 deluxe rooms available",
      requests.get(BASE + "/rooms/deluxe"), 200,
      lambda d: len(d) == 10)
check("check-in as user role refused",
      requests.post(f"{BASE}/api/bookings/{res_alice}/check-in",
                    json={"user_id": "1"}, headers=USER_H), 403)
check("check-in nonexistent reservation",
      requests.post(BASE + "/api/bookings/no-such-id/check-in",
                    json={"user_id": "1"}, headers=SERVICE_H), 404)
check("check-in wrong user_id refused",
      requests.post(f"{BASE}/api/bookings/{res_alice}/check-in",
                    json={"user_id": "2"}, headers=SERVICE_H), 403)
check("check-in alice succeeds (room 7001)",
      requests.post(f"{BASE}/api/bookings/{res_alice}/check-in",
                    json={"user_id": "1"}, headers=SERVICE_H),
      200, lambda d: d["status"] == "checked_in" and d["room_id"] == 7001)
check("double check-in alice refused",
      requests.post(f"{BASE}/api/bookings/{res_alice}/check-in",
                    json={"user_id": "1"}, headers=SERVICE_H), 409)
check("available standard rooms dropped from 10 to 9 after check-in",
      requests.get(BASE + "/rooms/standard"), 200,
      lambda d: len(d) == 9 and all(r["room_id"] != 7001 for r in d))
check("GET bookings?status=checked_in shows alice",
      requests.get(BASE + "/api/bookings", params={"status": "checked_in"}, headers=ADMIN_H),
      200, lambda d: len(d) == 1 and d[0]["room_id"] == 7001)

# ---- 5. Room services workflow (200, 201, 400, 401, 403, 404, 409, 422) ----
check("place service request without auth",
      requests.post(BASE + "/api/services/requests", json={
          "category": "cleaning", "reservation_id": res_alice
      }), 401)
check("bob cannot order service for alice",
      requests.post(BASE + "/api/services/requests", auth=BOB_AUTH, json={
          "category": "cleaning", "reservation_id": res_alice
      }), 403)
check("service order with quantity 0 rejected",
      requests.post(BASE + "/api/services/requests", auth=ALICE_AUTH, json={
          "category": "food",
          "reservation_id": res_alice,
          "items": [{"item_id": "veg_thali", "quantity": 0}],
      }), 422)
check("beverage item under food category rejected",
      requests.post(BASE + "/api/services/requests", auth=ALICE_AUTH, json={
          "category": "food",
          "reservation_id": res_alice,
          "items": [{"item_id": "coffee", "quantity": 1}],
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

r_clean = requests.post(BASE + "/api/services/requests", auth=ALICE_AUTH, json={
    "category": "cleaning",
    "reservation_id": res_alice,
    "guest_in_room": False,
    "permission_to_enter": True,
})
check("alice requests free cleaning = 0 paise", r_clean, 201,
      lambda d: d["amount_paise"] == 0 and d["status"] == "pending")
clean_id = field(r_clean, "service_id")

check("bob sees empty service list",
      requests.get(BASE + "/api/services/requests", auth=BOB_AUTH), 200,
      lambda d: d == [])
check("alice sees her 2 service requests",
      requests.get(BASE + "/api/services/requests", auth=ALICE_AUTH), 200,
      lambda d: len(d) == 2)
check("guest cannot change service status",
      requests.patch(f"{BASE}/api/services/requests/{svc_id}/status",
                     auth=ALICE_AUTH, json={"status": "in_progress"}), 403)
check("patch nonexistent service request returns 404",
      requests.patch(BASE + "/api/services/requests/no-such-svc/status",
                     auth=SERVICE_AUTH, json={"status": "in_progress"}), 404)
check("cannot skip pending -> completed",
      requests.patch(f"{BASE}/api/services/requests/{svc_id}/status",
                     auth=SERVICE_AUTH, json={"status": "completed"}), 409)
check("refused transition left food order pending",
      requests.get(BASE + "/api/services/requests", params={"status": "pending"}, auth=ALICE_AUTH),
      200, lambda d: len(d) == 2)
check("service marks food order in_progress",
      requests.patch(f"{BASE}/api/services/requests/{svc_id}/status",
                     auth=SERVICE_AUTH, json={"status": "in_progress"}),
      200, lambda d: d["status"] == "in_progress")
check("service marks food order completed",
      requests.patch(f"{BASE}/api/services/requests/{svc_id}/status",
                     auth=SERVICE_AUTH, json={"status": "completed"}),
      200, lambda d: d["status"] == "completed")
check("cannot modify completed service order",
      requests.patch(f"{BASE}/api/services/requests/{svc_id}/status",
                     auth=SERVICE_AUTH, json={"status": "cancelled"}), 409)
check("service cancels cleaning request",
      requests.patch(f"{BASE}/api/services/requests/{clean_id}/status",
                     auth=SERVICE_AUTH, json={"status": "cancelled"}),
      200, lambda d: d["status"] == "cancelled")

# ---- 6. Billing, payments (main.py), and revenue report (revenue.py) ----
check("alice bill = 15120 + 440 = 15560.0",
      requests.get(f"{BASE}/bill/{res_alice}"), 200,
      lambda d: d == {"amount to be paid": 15560.0})
check("bob bill = 8960.0 (no services)",
      requests.get(f"{BASE}/bill/{res_bob}"), 200,
      lambda d: d == {"amount to be paid": 8960.0})
check("bill rejects nonexistent reservation_id",
      requests.get(BASE + "/bill/no-such-id"), 400)
check("payment forbidden for service role",
      requests.post(f"{BASE}/payments/{res_alice}",
                    json={"x_role": "service", "password": SERVICE_PASS}), 403)
check("payment wrong admin password refused",
      requests.post(f"{BASE}/payments/{res_alice}",
                    json={"x_role": "admin", "password": "wrong"}), 403)
check("payment for nonexistent reservation returns 404",
      requests.post(BASE + "/payments/no-such-id",
                    json={"x_role": "admin", "password": ADMIN_PASS}), 404)
check("admin marks alice payment done",
      requests.post(f"{BASE}/payments/{res_alice}",
                    json={"x_role": "admin", "password": ADMIN_PASS}),
      200, lambda d: d == {"status": "paid", "reservation_id": res_alice})
check("GET bookings?room_id=7001 confirms payment='done' saved",
      requests.get(BASE + "/api/bookings", params={"room_id": 7001}, headers=ADMIN_H),
      200, lambda d: len(d) == 1 and d[0].get("payment") == "done")

check("revenue summary requires auth",
      requests.get(BASE + "/api/revenue/summary"), 401)
check("revenue summary forbidden for service role",
      requests.get(BASE + "/api/revenue/summary", auth=SERVICE_AUTH), 403)
check("revenue summary exact charges and deposit splits",
      requests.get(BASE + "/api/revenue/summary", auth=ADMIN_AUTH), 200,
      lambda d: d["currency"] == "INR"
                and d["report_complete"] is False
                and d["room_charges_paise"] == 2408000
                and d["room_charges_rupees"] == "24080.00"
                and d["completed_service_charges_paise"] == 44000
                and d["completed_service_charges_rupees"] == "440.00"
                and d["total_collected_paise"] is None
                and d["excluded_reservations"] == []
                and d["orphan_service_ids"] == []
                and len(d["included_reservations"]) == 2
                and d["included_reservations"][0]["checkin_30_percent_paise"] == 453600
                and d["included_reservations"][0]["checkout_70_percent_paise"] == 1058400)

# ---- 7. Check-out and customer summaries (200, 404, 409) ----
check("check-out bob refused before check-in",
      requests.post(f"{BASE}/api/bookings/{res_bob}/check-out",
                    json={"user_id": "2"}, headers=SERVICE_H), 409)
check("check-out alice succeeds -> room cleaning",
      requests.post(f"{BASE}/api/bookings/{res_alice}/check-out",
                    json={"user_id": "1"}, headers=SERVICE_H),
      200, lambda d: d["status"] == "checked_out" and d["room_status"] == "cleaning")
check("double check-out alice refused",
      requests.post(f"{BASE}/api/bookings/{res_alice}/check-out",
                    json={"user_id": "1"}, headers=SERVICE_H), 409)
check("room 7001 stays unavailable while cleaning (9 standard free)",
      requests.get(BASE + "/rooms/standard"), 200,
      lambda d: len(d) == 9 and all(r["room_id"] != 7001 for r in d))
check("GET bookings?room_id=7001 confirms checked_out saved",
      requests.get(BASE + "/api/bookings", params={"room_id": 7001}, headers=ADMIN_H),
      200, lambda d: len(d) == 1 and d[0]["status"] == "checked_out")
check("service request refused after check-out",
      requests.post(BASE + "/api/services/requests", auth=ALICE_AUTH, json={
          "category": "cleaning", "reservation_id": res_alice
      }), 409)
check("customer summary by username (alice)",
      requests.get(BASE + "/customers/id/alice"), 200,
      lambda d: d["user_id"] == 1
                and d["rooms_booked"] == 1
                and d["total_bill"] == 15120.0
                and d["days_stayed"] == 5)
check("customer summary by id (1)",
      requests.get(BASE + "/customers/search/1"), 200,
      lambda d: d["username"] == "alice" and d["rooms_booked"] == 1)
check("customer summary missing user returns 404",
      requests.get(BASE + "/customers/id/nobody"), 404)

# ---- 8. Overlap rules, occupancy update, and sold-out 409 (200, 201, 409) ----
check("back-to-back booking Dec 16-17 reuses room 7001 (2800.0)",
      requests.post(BASE + "/api/bookings/prebook", headers=USER_H, json={
          "user_id": "1",
          "room_type": "standard",
          "check_in": "2026-12-16",
          "check_out": "2026-12-17",
      }),
      201, lambda d: d["room_id"] == 7001 and d["total_price"] == 2800.0)

suite_ids = []
for _ in range(10):
    r = requests.post(BASE + "/api/bookings/prebook", headers=USER_H, json={
        "user_id": "1",
        "room_type": "suite",
        "check_in": "2026-12-25",
        "check_out": "2026-12-26",
    })
    if r.status_code == 201:
        suite_ids.append(field(r, "room_id"))

check("auto-assign fills all 10 suite rooms (6001..6010)",
      requests.get(BASE + "/api/bookings", headers=ADMIN_H), 200,
      lambda d: suite_ids == list(range(6001, 6011)) and len(d) == 13)
check("11th overlapping suite rejected (sold out)",
      requests.post(BASE + "/api/bookings/prebook", headers=USER_H, json={
          "user_id": "1",
          "room_type": "suite",
          "check_in": "2026-12-25",
          "check_out": "2026-12-26",
      }), 409)
check("refused 11th suite left total booking count at 13",
      requests.get(BASE + "/api/bookings", headers=ADMIN_H), 200,
      lambda d: len(d) == 13)
check("quote for Dec 25-26 reflects 33.33% projected occupancy (10/30)",
      requests.get(BASE + "/pricing/quote", params={
          "room_type": "suite", "check_in": "2026-12-25", "check_out": "2026-12-26"
      }),
      200, lambda d: d["projected_occupancy_percent"] == 33.33 and d["total_price"] == 7840.0)

# ---- 9. Delete customer with JSON body (204, 403, 404) ----
check("delete temp as service role refused",
      requests.delete(BASE + "/customer/delete/",
                      params={"x_role": "service"},
                      json={"username": "temp", "password": "pass99"}), 403)
check("delete temp with wrong password refused",
      requests.delete(BASE + "/customer/delete/",
                      json={"username": "temp", "password": "wrongpw"}), 403)
check("refused delete kept temp user alive",
      requests.get(BASE + "/customers/id/temp"), 200,
      lambda d: d["user_id"] == 3 and d["rooms_booked"] == 0)
check("delete nonexistent user returns 404",
      requests.delete(BASE + "/customer/delete/",
                      json={"username": "ghost", "password": "pass99"}), 404)
check("delete temp user returns 204",
      requests.delete(BASE + "/customer/delete/",
                      json={"username": "temp", "password": "pass99"}), 204)
check("deleted temp user is gone (404)",
      requests.get(BASE + "/customers/id/temp"), 404)

print("\nPassed: " + str(passed) + "   Failed: " + str(failed))
sys.exit(1 if failed > 0 else 0)