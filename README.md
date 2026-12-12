# HotelOS

A student-built hotel operations application with a **FastAPI backend**, a **Vite / vanilla JavaScript frontend**, and **JSON-file storage**. HotelOS brings together guest registration, room pricing, pre-booking, check-in/check-out, service orders, payment recording, and revenue summaries for a single hotel.

> Development prototype. Use local test data and one backend worker. The frontend and some legacy routes need alignment with the current backend; see [Current limitations](#current-limitations).

## Features

- Guest registration and login.
- Room inventory and room-type lookup.
- Itemized pricing for Standard, Deluxe, and Suite rooms.
- Pre-booking with automatic room assignment based on requested category and overlapping reservation dates.
- Staff check-in and checkout with reservation and room-state checks.
- Food, beverage, and cleaning requests with server-calculated prices.
- Service status tracking: pending, in progress, completed, or cancelled.
- Per-booking bills and explicit recording of cumulative payments received.
- Revenue summaries that distinguish charges, known collections, and unknown payment totals.
- Integer-paise amounts plus readable rupee fields in bill, payment, and revenue responses.
- Interactive API documentation through Swagger UI.

## Technology

| Layer | Tools |
| --- | --- |
| Backend | Python, FastAPI, Uvicorn |
| Validation | Pydantic |
| Configuration | python-dotenv |
| Storage | Local JSON files |
| Frontend | HTML, CSS, JavaScript, Vite |
| Collaboration | Git and GitHub |

## Project structure

| Path | Purpose |
| --- | --- |
| `main.py` | Application entry point, router registration, CORS, user/staff and inventory endpoints |
| `prebook.py` | Registration/login through prebooking, automatic room assignment, booking list |
| `routers/pricing.py` | Itemized stay quotes and occupancy-based pricing |
| `routers/stays.py` | Main booking check-in/check-out, bills, payment recording |
| `services.py` | Menu, service requests, service authentication and status changes |
| `revenue.py` | Read-only charge and collection summaries |
| `money_utils.py` | Adds readable rupee fields to paise-based responses |
| `reservations.py` | Additional room lookup and legacy reservation routes; see limitations |
| `storage.py` | Basic JSON read/write helpers used by legacy code |
| `simulation_clock.py` | Simulation-clock utility; the main stay routes use actual server dates/times |
| `users.json` | Local guest records |
| `rooms.json` | Room categories and nested room inventory |
| `reservations.json` | Booking records and payment confirmations |
| `services.json` | Runtime service records; created on the first successful request if absent |
| `frontend/` | Vite frontend, styles, and API client |
| `checkhotel.py` | Existing HTTP integration-check script with fixture/date assumptions |
| `requirements.txt` | Backend dependencies |

## Backend setup

Use a modern Python installation compatible with Pydantic 2 (Python 3.11+ is a practical starting point). Git is needed to clone the repository. The frontend additionally needs Node.js and npm compatible with the included Vite version.

### Windows PowerShell

For a fresh checkout:

```powershell
git clone https://github.com/hotelos-team/HotelOS.git
cd HotelOS
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If you already have a clone such as `HotelOS-git`, open that folder instead of cloning again. Commands below must run from the folder containing `main.py`.

### Configuration

Configure `important.env` locally in the project root with these keys:

```dotenv
Admin_pass=REPLACE_WITH_YOUR_LOCAL_ADMIN_PASSWORD
Service_pass=REPLACE_WITH_YOUR_LOCAL_SERVICE_PASSWORD
a=REPLACE_WITH_THE_EXISTING_POSITIVE_INTEGER
b=REPLACE_WITH_THE_EXISTING_INTEGER
```

The values shown are placeholders. `a` and `b` must be integers compatible with the existing guest records. Changing them without migrating saved passwords breaks guest authentication. Ask the team for the local configuration; do not put real credentials in this README.

Ensure `rooms.json`, `users.json`, and `reservations.json` contain valid project data. Room inventory uses category objects containing a `room` list. Keep a backup before testing: API requests modify these files.

The current repository includes `important.env`; treat any committed credentials as demo values. Real deployments need fresh secrets stored outside version control.

### Start the API

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8002
```

If dependencies are already installed in your normal Python environment, you can instead run:

```powershell
py -m uvicorn main:app --reload --port 8002
```

| Page | Local URL |
| --- | --- |
| Swagger UI | http://127.0.0.1:8002/docs |
| ReDoc | http://127.0.0.1:8002/redoc |
| OpenAPI schema | http://127.0.0.1:8002/openapi.json |
| Health check | http://127.0.0.1:8002/health |

Keep the terminal running. Stop the server with **Ctrl+C**. Run one worker; the JSON storage is not designed for multi-process writes.

### Linux / macOS

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn main:app --reload --port 8002
```

The same configuration and data requirements apply.

## Frontend setup

In a second terminal:

```powershell
cd frontend
npm ci
```

Create or edit `frontend/.env.local`:

```dotenv
VITE_API_URL=http://127.0.0.1:8002
```

Then run:

```powershell
npm run dev
```

Open the address printed by Vite, normally `http://localhost:5173`. Restart Vite after changing the environment file. The client otherwise defaults to a remote backend, so set the local API URL explicitly when testing local changes.

To build and preview:

```powershell
npm run build
npm run preview
```

**Integration status:** the frontend can be started, but its API client still contains older staff-login, inventory, user-booking, and booking-payload conventions. Use Swagger for the full backend workflow until these are updated. Starting the frontend does not establish that every screen works with the current API.

## API access

The prototype currently uses multiple access mechanisms:

| Area | Mechanism |
| --- | --- |
| Pre-booking creation | `X-Role: user` or `X-Role: admin` |
| All-booking list | `X-Role: admin` |
| Main check-in/check-out | `X-Role: admin`, `manager`, or `service` |
| Service requests | HTTP Basic; guest credentials or staff accounts |
| Service status changes | HTTP Basic; `Admin` or `Service` |
| Bills, payment recording, revenue | HTTP Basic; `Admin` only |
| `POST /rooms`, `POST /users`, `POST /staff_login` | JSON body with `x_role` and `password` |

In Swagger, click **Authorize** for HTTP Basic and use username `Admin` with your local `Admin_pass`, or `Service` with `Service_pass`. Basic staff usernames are case-sensitive. For JSON staff login and inventory requests, use lowercase `admin` or `service` as appropriate.

Example inventory request body for `POST /rooms`:

```json
{
  "x_role": "admin",
  "password": "YOUR_LOCAL_ADMIN_PASSWORD"
}
```

`X-Role` is currently a caller-supplied header, not proof of identity. These checks must be replaced with consistent authenticated authorization before public production use.

## Main endpoints

The running `/docs` and `/openapi.json` describe the exact schema for your checkout.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Backend health |
| POST | `/api/prebook/register` | Register a guest and obtain a user ID |
| POST | `/api/prebook/login` | Check guest credentials |
| POST | `/staff_login` | Check staff credentials |
| POST | `/rooms` | Admin room inventory |
| GET | `/rooms/{room_type}` | Empty, clean rooms of an exact category; not date-based availability |
| GET | `/pricing/quote` | Quote by `room_type`, `check_in`, and `check_out` |
| POST | `/api/bookings/prebook` | Book by room type and dates; assign a room |
| GET | `/api/bookings` | Admin list; optional `status` and `room_id` filters |
| POST | `/api/bookings/{reservation_id}/check-in` | Check in a guest |
| POST | `/api/bookings/{reservation_id}/check-out` | Check out and mark the room for cleaning |
| GET | `/api/bookings/{reservation_id}/bill` | Booking charges, payments, balance |
| PUT | `/api/bookings/{reservation_id}/payments` | Record cumulative receipts |
| GET | `/api/services/menu` | Food/beverage menu and prices |
| POST | `/api/services/requests` | Place a service request |
| GET | `/api/services/requests` | List requests; optional status filter |
| PATCH | `/api/services/requests/{service_id}/status` | Staff update of service status |
| GET | `/api/revenue/summary` | Admin revenue/collection summary |

Additional account and customer lookup routes are defined in `main.py`. The older `/reservations/...` stay routes are also registered but should not be used for the workflow below; see limitations.

## Sequential Swagger test

Use disposable local data. In Swagger, open an endpoint, select **Try it out**, enter values, and select **Execute**. Inspect the actual server response rather than the example schema.

1. **Register a guest** with `POST /api/prebook/register`, using a unique test username and password. Copy the returned `user_id`.
2. **Inspect room inventory** through `POST /rooms`. Select a category with a clean, empty room for an immediate check-in test.
3. **Get a quote** through `GET /pricing/quote`, using a supported room type and ISO dates (`YYYY-MM-DD`). For immediate check-in, use the server's current date as arrival and a later date as departure.
4. **Create a booking** with `POST /api/bookings/prebook`, setting `X-Role` to `admin` or `user`. Replace the placeholders in this body:

   ```json
   {
     "user_id": "USER_ID_FROM_REGISTRATION",
     "room_type": "standard",
     "check_in": "YYYY-MM-DD",
     "check_out": "YYYY-MM-DD"
   }
   ```

   Copy the returned `reservation_id` and assigned `room_id`. The current request model accepts `room_type`, not a manually selected `room_id`.

5. **Check in** with `POST /api/bookings/{reservation_id}/check-in`, `X-Role: admin`, and `{"user_id":"USER_ID_FROM_REGISTRATION"}`. The booking must be eligible, today must fall within the stay window (checkout date excluded), and the assigned room must be empty and clean.
6. **Read the bill** and record any confirmed check-in receipt using the payment endpoint. Use the actual bill's `checkin_30_percent_paise` value when following the team's 30% room-payment policy, accounting for existing advances.
7. **Get the service menu**, then place an order:

   ```json
   {
     "reservation_id": "RESERVATION_ID_FROM_BOOKING",
     "category": "food",
     "items": [{"item_id": "veg_sandwich", "quantity": 1}],
     "notes": "Local test order"
   }
   ```

   Use an ID returned by the menu. Copy the new `service_id`; it is different from the reservation ID.

8. **Start and complete the service** by calling the PATCH status endpoint twice: first `{"status":"in_progress"}`, then `{"status":"completed"}`. A direct pending-to-completed transition is rejected.
9. **Read the updated bill** and record the final cumulative room/service payments after receipt. Do not record only the latest instalment.
10. **Check out** through `/api/bookings/{reservation_id}/check-out`. The reservation becomes `checked_out`; the room becomes `cleaning` with `clean: false`.
11. **Check revenue** through `/api/revenue/summary`. Locate the new reservation and verify its recorded payments and remaining balance. Historical incomplete bookings may keep the overall report incomplete.
12. **Check rejection behavior:** another service order for the checked-out reservation should return `409`.

## Money and payment rules

### Paise versus rupees

Integer fields ending in `_paise` are the canonical amounts used by services and payment recording. **100 paise = INR 1.00**.

```json
{
  "room_total_paise": 100000,
  "room_total_rupees": "1000.00"
}
```

`money_utils.py` adds display strings ending in `_rupees` to bill, payment, and revenue responses. These are two representations of the same amount, not separate charges. Unknown values remain `null`. Service endpoints still return their existing paise fields. Pricing quotes and legacy `total_price`/`advance_paid` fields use rupees.

### Payment recording

Payment endpoints record staff-confirmed money received. They do not charge a card, transfer money, or contact a payment gateway.

Example: if room charges are INR 1,000 and completed services are INR 120, the fully paid cumulative totals are:

```json
{
  "room_paid_paise": 100000,
  "service_paid_paise": 12000,
  "confirmed": true
}
```

If INR 300 was paid earlier and INR 700 now, the room total is still `100000`, not `70000`. Repeating the same totals does not add the payment twice. The endpoint rejects decreases below recorded payments/advances and totals exceeding the corresponding charges. Refunds require a separate workflow.

The bill exposes the planned **30% check-in / 70% checkout split for room charges**. Recording these receipts is explicit: check-in/check-out do not automatically collect money or require a settled balance.

### Reading the revenue report

- Room charges and completed service charges describe charges, not necessarily cash received.
- Pending/in-progress service amounts appear separately as estimates.
- Missing cumulative payment data remains unknown (`null`), rather than becoming zero.
- `payments_complete` means the booking has both cumulative payment totals recorded; it does not necessarily mean the balance is zero.
- `report_complete` reflects data completeness, not whether every guest has paid in full.
- `known_recorded_*` totals may include advances without verified final totals.
- `excluded_reservations` identifies invalid records; orphan service IDs identify broken booking links.
- The report has no date filter and includes future booking charges. It is not a period-based earned-revenue accounting report.

## Pricing model

These are the current project constants, not a statement of applicable hotel tax rules.

| Room type | Base nightly rate |
| --- | ---: |
| Standard | INR 2,500 |
| Deluxe | INR 4,000 |
| Suite | INR 6,500 |

| Estimated occupancy | Multiplier |
| --- | ---: |
| Below 50% | 1.0 |
| 50% through 75% | 1.2 |
| Above 75% through 90% | 1.4 |
| Above 90% | 1.5 |

Friday and Saturday nights add INR 500 per night. The checkout date is not charged as a night. The implementation then adds a configured 12% GST component. Quotes include the occupancy estimate and a price breakdown; no advance-booking or VIP discount is implemented.

## Current limitations

- **Prototype storage and security:** JSON files need a single worker; production use requires a transactional database, secure password hashing, and consistent authentication.
- **Frontend and legacy routes:** some frontend requests use older API formats, and legacy reservation handlers contain unresolved errors. Use Swagger and the `/api/bookings/...` stay routes for testing.
- **Stay operations:** booking assignment checks date overlaps; check-in separately checks room readiness. Automatic checkout, housekeeping completion, and service expiry by date are not implemented in the main workflow.
- **Payments and reports:** payments are recorded manually, with no gateway or refund workflow. Revenue summaries have no date filter and can remain incomplete when historical payment data is missing.

## Testing and troubleshooting

Use the Swagger sequence above as a manual integration check. This README was checked against repository source; it does not claim a fresh successful end-to-end test run.

`checkhotel.py` is an existing HTTP test script. It targets port `8000`, uses fixed December 2026 dates, assumes particular fixture data and user IDs, and creates/modifies records. It imports `requests`, which is not currently in `requirements.txt`. Before using it, inspect and update its base URL, dates, expected values, and fixtures, and install `requests` in the test environment. Run only against disposable data. It is not a clean-database fixture manager or a guaranteed passing test suite.

| Symptom | Check |
| --- | --- |
| Cannot import `main` | Run Uvicorn from the folder containing `main.py` |
| Cannot import `money_utils` | Ensure `money_utils.py` is saved beside `main.py` and defines `add_rupee_fields` |
| `401` on Basic-auth routes | Check the username's case and local configured password |
| `403` | Check the endpoint's role/authentication mechanism and reservation ownership |
| `409` on a service request | Confirm the reservation is checked in and its linked room occupied |
| `409` during check-in | Check stay dates, reservation state, room cleanliness, and occupancy |
| `422` | Match Swagger's request schema; current prebooking requires `room_type` |
| Incomplete revenue report | Inspect warnings, excluded records, and missing cumulative payments |
| Frontend fails but Swagger works | Check `VITE_API_URL` and the API-client compatibility gaps above |

## Contributing

Keep changes focused and review them before committing. From a clean, up-to-date working tree:

```bash
git switch main
git pull --ff-only origin main
git switch -c your-name/short-description
git add path/to/changed-file
git diff --cached
git commit -m "Describe the change"
git push -u origin your-name/short-description
```

Open a pull request with **base `main`** and your branch as **compare**. Resolve conflicts and review the changes before merging. Stage explicit paths so local test records, credentials, caches, and unrelated changes are not accidentally included.

## License

No license file is currently included. The team should choose and add a license before describing the project as available under a particular open-source license.
