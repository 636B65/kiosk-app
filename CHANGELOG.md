# Changelog

All notable changes to the Kiosk App are documented in this file.

From 1.1.0 on, versions follow [Semantic Versioning](https://semver.org/): **MAJOR** for
changes that break existing installations or API clients, **MINOR** for new features that
stay backwards compatible, **PATCH** for bug and security fixes only.

## [1.6.9] - 2027-01-02

### Fixed

- Update FastAPI to 0.170.1 and httpx2 to 2.18.4. Refresh the backend
  Python and ClusterFuzzLite builder image digests.

Checks: 106 backend tests, ruff, mypy, JavaScript syntax and the full
browser suite.

## [1.6.8] - 2026-12-29

### Fixed

- Keep the payment lookup button and PIN field accessible when username
  suggestions appear. Ignore late replies from earlier searches.
- Run the Docker smoke test on the frontend container's bridge address.
  A runner already using port 443 can now test the real HTTP redirect, TLS
  certificate, login and release metadata without a port conflict.
- Update FastAPI to 0.168.4, Uvicorn to 0.58.0 and python-multipart to
  0.0.37. Refresh Playwright, Ruff, mypy, the fuzz builder and Pages upload action.

## [1.6.7] - 2026-12-23

### Fixed

- Group monthly and weekday customer statistics in the same time zone as
  the order history, including across daylight saving changes. Clients
  without a recognized browser time zone continue to use UTC.

## [1.6.6] - 2026-12-23

### Security

- Wrong customer PINs sent at the same moment are now all counted. Before,
  parallel guesses could share one attempt and so slip past the lock after five.

### Fixed

- **Offline bundles:** `build-offline.sh` saved the images without a name, so a new
  offline installation could not start and an update kept running the old version.
  Build a new bundle with this release. `deploy-offline.sh` now fails clearly instead of
  trying to build or pull images.
- Order, payment, audit and backup times are shown in the browser's time zone. They were
  UTC times shown as if they were local, one or two hours off in Sweden, and orders
  around midnight landed in the wrong month of the history and account statement.
- Cancelled orders no longer count in a customer's statistics (total spent, average, items,
  most bought, per month and weekday) or in the month totals of the order history.
- The cart follows price changes, and an idle kiosk fetches new prices, specials and stock.
  Before, the cart could show another price than the one charged.
- Editing a user waits for the saved name and status. Saving quickly could blank the
  name and deactivate the account. Admins can no longer deactivate themselves.
- "All" is highlighted again after choosing another category, and no longer triggers the
  inactivity warning on an empty kiosk.
- Renaming a category to a name that exists gives an error message instead of a server error.
- A new product no longer shows the deliveries of a deleted product with the same ID.
- Report tables say "Orders" when they count all sales, not only "Paid orders".
- API: updates with `null` for a required product or category field, and report ranges out
  of bounds, are refused with 422.

Checks: 105 backend tests, 5 offline-bundle tests, ruff, mypy, JavaScript syntax and the
full browser suite.

## [1.6.5] - 2026-12-19

### Changed

- Rebuild the frontend with nginx 1.31.11. Update the backend to FastAPI
  0.168.1 and Uvicorn 0.57.0.
- Refresh the fuzzing base image, Playwright, Ruff and the CodeQL uploader.

## [1.6.4] - 2026-12-15

### Fixed

- Use the same UTC payment deadline as checkout for overdue warnings
  and demo purchases, even when the browser uses another time zone.

## [1.6.3] - 2026-12-15

### Fixed

- Offline deployment now stages and checks the bundle before changing the
  target. Updates preserve the live database, PIN pepper and TLS files.
- Database seeds and backups use consistent SQLite snapshots, including
  changes in the write-ahead log. Install Python 3 on the offline target
  and use the updated deploy script.

## [1.6.2] - 2026-12-03

### Security
- Rebuilt on the current base images: `python:3.12-slim` for the backend and `nginx:alpine` for
  the frontend (both still apply OS security updates at build time), and the current
  ClusterFuzzLite base image.

### Tests
- Backend: 98 tests (unchanged).

## [1.6.1] - 2026-12-03

### Security
- **uvicorn 0.54.0 -> 0.55.0** in the backend image; dev/test: httpx2 2.17.0.
- Current ClusterFuzzLite base image.
- `pip-audit` reports no known vulnerabilities in the backend dependencies.

### Tests
- Backend: 98 tests (unchanged).

## [1.6.0] - 2026-11-24

### Added
- **Money** (admin **Money**). Enter what you bought in (**Purchases**: amount, date, supplier,
  note). The date may be any earlier day, so a batch that was already bought and stocked is entered
  afterwards, and a purchase can be edited or deleted later. As customers buy on credit and
  you mark their orders as paid, the money lands in the **store balance**: *paid orders + extra
  payments - purchases*. While orders are still unpaid it also shows where you end if everyone
  pays; once everyone has paid it reads plus, minus or even. The balance is always computed
  from the data, so it stays right if an order goes back to unpaid or is cancelled, or a purchase
  is corrected. The dashboard has a Store balance card; API: `GET /api/reports/balance`,
  `/api/purchases`, `summary.store_balance`; the CSV export has `store_balance` and `purchases`
  sections.
- **Extra payments.** When a customer pays their debt plus a bit more, Reset payment has an
  optional *Extra amount* (and a customer can get an extra payment from the Customers and
  Money pages). It counts as store income that covers shrinkage; it is **not** credit on the
  customer, whose balance, totals and statement stay as they were. The Money page compares the
  extra payments with the shrinkage found by counts. API: `POST /api/customers/{u}/extra-payment`,
  `reset-payment` takes `{"extra_amount", "note"}` (no body still works), `/api/extra-payments`.
  Audited as `customer.extra_payment`.
- **Pay.** A *Pay* button on the kiosk (and in the user lookup, with the amount and the username
  as the message to write) tells customers how to pay. The admin chooses what is shown in
  Settings: bank account, phone number (e.g. Swish), QR code (uploaded image), link or free text,
  each with a name, a note and a *Show on kiosk* switch, plus an instruction above them. The button
  appears once at least one method is shown. Payment info is validated on save (settings
  `payment_methods`, `pay_instructions`; QR upload `POST /api/settings/payment-qr`) and rendered
  as text, with no external services, so it works offline.

### Changed
- Reset payment from a customer's history now asks for confirmation like the table button does.
- The demo (GitHub Pages) mirrors everything above and ships with example purchases, an extra
  payment and payment methods.

### Tests
- Backend: 98 tests (new: purchases with past dates and validation, the balance as paid + extra -
  purchases, credit vs paid, plus/minus/even once everyone has paid, extra payments are no
  customer credit, shrinkage coverage, CSV/summary, payment method validation, QR upload and
  cleanup). E2E: 61 steps (new: purchases and the balance, an extra amount in Reset payment, the
  settled summary, the Pay button, Pay from the lookup, a QR code upload).

## [1.5.4] - 2026-11-24

### Security
- **nginx 1.31.9 -> 1.31.10** in the frontend image. It fixes CVE-2026-132779 (excessive CPU
  with `ssl_early_data`; the shipped config does not enable early data, but custom configs
  might) and CPU hogging with SSL connections to backends.
- **Python 3.12.15 -> 3.12.16** in the backend image (latest `python:3.12-slim`), and the
  current ClusterFuzzLite base image. Both images still apply OS security updates at build time.
- github/codeql-action 4.39.5 (Scorecard SARIF upload).
- The Python dependencies are already current; `pip-audit` reports no known vulnerabilities.

### Tests
- Backend: 88 tests (unchanged).

## [1.5.3] - 2026-11-21

### Fixed
- **Customer PINs with a trailing newline were accepted.** `"1234\n"` passed the 4-8 digit
  rule, because the regular expression's `$` also matches before a final newline. A PIN set
  that way could never be typed at the kiosk again, so the customer was locked out until staff
  removed it with Reset PIN. The check now requires the whole value to be digits
  (`re.fullmatch`). Found by ClusterFuzzLite in kiosk-app-ms, which shares this code.

### Tests
- Backend: 88 tests; the PIN validation test now also rejects trailing newlines, trailing
  spaces and non-ASCII digits.

## [1.5.2] - 2026-11-21

### Security
- **nginx 1.31.8 -> 1.31.9** in the frontend image. 1.31.9 fixes, among others, a buffer
  overflow with `try_files` + `alias` (CVE-2026-125283), an HTTP/2 flow-control window
  overflow (CVE-2026-123007), use-after-free in HTTP/2 and HTTP/3 when worker_connections run
  out (CVE-2026-123633, CVE-2026-121810), a resolver use-after-free (CVE-2026-123634) and SNI
  confusion for stream client certificates (CVE-2026-120967). The kiosk serves HTTP/2 and uses
  `try_files`, so upgrade.
- Both images now apply the OS security updates published after their base image was built
  (`apk upgrade` / `apt-get upgrade` at build time).
- Python dependencies updated: fastapi 0.165.0, SQLAlchemy 2.1.9, pydantic 2.14.4,
  python-multipart 0.0.34 (plus their dependencies); dev: ruff 0.17.6, httpx2 2.16.2.
  `pip-audit` reports no known vulnerabilities in the lock files.
- Workflow actions updated: ossf/scorecard-action 2.6.0.

### Tests
- Backend: 88 tests (unchanged).

## [1.5.1] - 2026-11-18

### Security
- **Supply-chain hardening (OpenSSF Scorecard).** Every GitHub Action is pinned to a commit
  SHA, the Docker base images (`python:3.12-slim`, `nginx:alpine`) to digests, and the
  Python dependencies to hashes: `backend/requirements*.txt` are now pip-compile lock files
  generated from `requirements*.in` and installed with `--require-hashes` (same versions as
  before). Workflows run with read-only tokens unless a job needs more.
- Published images get signed build provenance attestations (`gh attestation verify`), and
  each GitHub Release a provenance file (`*.intoto.jsonl`) for its image digests.
- New checks: OpenSSF Scorecard and ClusterFuzzLite (CodeQL already runs as GitHub's default
  setup) with Atheris fuzzers for usernames, PINs, CSV cells, request payloads and due dates.
- `SECURITY.md` with private vulnerability reporting; Dependabot now also updates the base
  image digests (Python stays on 3.12).
- The project is licensed under the MIT license (`LICENSE`).

### Tests
- Backend: 88 tests (unchanged); 4 Atheris fuzz targets in `tests/fuzz/` (ClusterFuzzLite on
  pull requests and weekly).

## [1.5.0] - 2026-11-09

### Added
- **Inventory counts and shrinkage** (admin **Inventory**). Count the shelf and enter what
  you found; the stock is set to the count and the difference is booked with a reason
  (missing, damaged, expired, count correction, other) instead of being silently
  corrected. A **Shrinkage** report shows missing and extra units per product, valued at
  the purchase price, for today/this week/this month/all time, plus a list of recent
  counts. Each line is saved only if the system stock is still what the count sheet showed;
  a product sold during the count is reported back to count again, so a count never wipes
  out a sale. API: `POST /api/inventory/counts`, `GET /api/inventory/adjustments`,
  `GET /api/reports/shrinkage?period=`; audited as `product.count`.
- **Reorder suggestions** (admin **Reorder**). How much to order of each product so it
  lasts the chosen number of days at the recent sales pace, on top of its low-stock
  threshold (order = sales per day x days to cover + threshold - stock), with the estimated
  purchase cost. Adjustable history and cover period, CSV export and a print view. API:
  `GET /api/reports/reorder` and `/api/reports/reorder.csv`.
- **Account statements** (admin **Customers -> Statement**). A printable statement per
  customer for a month or all time: balance at the start, purchases with their items,
  payments, balance at the end, and the balance to pay today with its due date.
- Printing shows only the statement or the page content, always black on white, whatever
  the theme.
- **Sales figures count credit.** Top customers, top products, the sales cards, the
  "last 14 days" chart, margins and the CSV export now count every order that is not
  cancelled, dated when it was bought, so unpaid purchases on the tab are included. A
  switch on the dashboard and on Reports, **All sales (incl. credit) / Paid only**, shows
  the previous view: paid orders on the day they were paid. The choice is remembered per
  browser. API: `basis=sales|paid` (default `sales`) on `/api/reports/summary`,
  `/top-products`, `/customer-insights`, `/sales-by-day`, `/margins` and `/export.csv`.
  Payment figures (outstanding balance, last payment, a customer's total paid) are
  unchanged.
- **`docker-compose.prebuilt.yml`**: runs the published GHCR images without cloning or
  building (quick start in the README). CI validates the file.

### Changed
- Report endpoints default to `basis=sales` (credit included). Pass `basis=paid` for the
  former paid-only figures.
- The stock invariant now includes counts: stock = start + deliveries + count adjustments
  - units in orders that are not cancelled.
- CSV formula neutralising is shared by the report and reorder exports.

### Tests
- Backend: 88 tests (new: counts set stock and record the difference, a count never
  overwrites a sale made during it, validation and auth, shrinkage valued at cost, reorder
  maths and CSV, CSV formula neutralising, credit orders in top lists, sales, margins and
  CSV on the default basis but not on `basis=paid`). E2E: 53 steps (new: count books
  shrinkage, reorder shows the counted product and exports CSV, statement balances and
  prints, the sales/paid switch).

## [1.4.0] - 2026-11-08

### Fixed
Stock could drift away from the shelf **without anything being stolen**. A test harness
that drives a live, multi-threaded backend found these paths. It checks after every scenario
that stock = start + deliveries - units in orders that are not cancelled.
- **Double-tap on Buy** placed the order twice: the items were booked twice and the customer
  was charged twice. The kiosk now ignores a second submit while the first is on its way.
- **Delivery (restock) or cancellation at the same moment as a sale** overwrote the sale's
  stock decrement (read-modify-write). Both now change the stock in a single SQL statement.
- **Saving the product form** wrote back the stock the form showed when it was opened,
  wiping out sales made meanwhile. The form now only sends the stock when the admin changed
  it, together with the value it showed (`expected_stock`). If the stock moved since, the
  save is refused (409) and nothing is changed.
- **Double-clicking Cancel** could restore the stock twice. Status changes are now
  compare-and-set, so only one of two simultaneous changes wins (the other gets 409).
- **Cancel at the same moment as Reset payment** could turn into "paid, then cancelled",
  which (by design) does not restore stock, so the items vanished from the count. The admin
  buttons now send `expected_status=pending` and the server refuses (409) if the order is no
  longer pending. Reset payment and self-mark-paid also skip an order cancelled meanwhile.
- **A cancelled order could be reopened or marked paid** through the API. Its stock had
  already been restored, so it was counted as sold and in stock at once. Cancelled is now
  final (409).
- Two simultaneous first purchases by a **new customer** failed with a server error (500)
  for one of them. The second now waits for the customer the first created and goes through.

### Added
- `PATCH /api/orders/{id}/status?expected_status=` and `expected_stock` on
  `PUT /api/products/{id}` (both optional) for compare-and-set updates.

### Tests
- Backend: 81 tests (8 new stock-consistency tests, several with simultaneous requests,
  which fail on 1.3.0). E2E: 49 steps (new: a double-tapped Buy places one order). Ruff,
  mypy and JavaScript syntax pass.

## [1.3.0] - 2026-11-08

### Added
- **Theme switch** in the footer (kiosk and admin): **Auto** follows the device's
  light/dark setting, **Light** and **Dark** force a theme regardless of the device. In
  1.2.0 a device in dark mode always got the dark theme. The choice is remembered per
  browser (`localStorage["kiosk_theme"]`) and applied before the first paint by the new
  `js/theme.js`, so the page never flashes the wrong colours.

### Fixed
- Admin pages with wide tables (orders, products, customers) made the whole page wider
  than the screen on smaller displays (e.g. a 1000 px tablet), cutting off the last column.
  The admin content area now shrinks next to the sidebar and scrolls its tables instead.

### Tests
- E2E: 48 steps (new: the theme switch overrides a dark and a light device, and the choice
  survives a reload). Backend 73 tests, Ruff, mypy and JavaScript syntax pass.

## [1.2.0] - 2026-11-06

### Added
- **Dark mode.** The kiosk and the admin panel follow the device's light/dark setting
  (`prefers-color-scheme`). All colours come from CSS variables with a dark palette (cards,
  inputs, tables, status badges, dialogs, lookup suggestions, login). The page declares
  `color-scheme: light dark`, so browsers no longer apply their own "auto dark" filter,
  which produced poor contrast on phones and tablets.

### Fixed
- The PIN field and "Forgot your PIN?" were visible in the Buy and User lookup dialogs
  before any PIN was asked for (since 1.1.0). `.form-group`'s `display: flex` overrode
  the `hidden` attribute; a global `[hidden] { display: none !important; }` rule fixes it,
  and the E2E suite now checks that the field stays hidden until it is needed.
- Admin tables: the action buttons column (Mark paid/Cancel, Restock/Edit/Delete, ...) was
  a flex box instead of a table cell, so row lines and the hover highlight stopped before
  it and rows could misalign.
- The admin sidebar scrolls on short screens, so the last menu items and **Sign out** are
  always reachable (e.g. a tablet in landscape).

### Changed
- Dependency updates (Dependabot #43, #44):
  - backend: pydantic 2.14.1 -> 2.14.2 (security fixes GHSA-qpmf-fgh3-ff25 and
    GHSA-3r8g-cqwr-jr29), pydantic-settings 2.16.1 -> 2.16.2, python-multipart
    0.0.32 -> 0.0.33;
  - backend dev tools: pytest 9.1.1 -> 9.2.0, Ruff 0.17.2 -> 0.17.3, mypy 2.4.0 -> 2.4.1.
    pytest 9.2's breaking change only concerns `-c`, which this repo does not use.

### Tests
- Backend 73 tests, E2E 47 steps (now also asserting the PIN field stays hidden until
  asked for) on Node 24.22.1; Ruff 0.17.3 and mypy 2.4.1 pass on Python 3.12. Every
  kiosk and admin view was checked in light and dark mode in a browser.

## [1.1.1] - 2026-10-30

### Changed
- Dependency updates (Dependabot #39, #40):
  - backend: FastAPI 0.149.0 -> 0.162.0, SQLAlchemy 2.1.5 -> 2.1.6,
    pydantic-settings 2.16.0 -> 2.16.1;
  - backend dev tools: httpx2 2.15.1 -> 2.16.0, Ruff 0.17.1 -> 0.17.2.
- FastAPI 0.160 and 0.162 change how parameter models handle extra fields and how omitted
  boolean form fields default. The app uses neither (its only form input is the product
  image upload), so no code changes were needed.

### Fixed
- E2E: the self-scanning step sometimes timed out (it failed CI on `main` after 1.1.0).
  The blocked-checkout step left a Chocolate Bar in the persisted cart, so the cart badge
  already read 1 before the first scan, and the step's wait for 2 could miss the jump
  from 1 to 3. The blocked-checkout step now empties its cart, and the scan step starts
  from an empty cart. The app itself was not affected.

### Tests
- With both updates on top of 1.1.0: backend 73 tests, E2E 47 steps (Node 24.22.1),
  Ruff 0.17.2 and mypy pass on Python 3.12 with the pinned requirements. The Docker + TLS
  smoke job runs in CI.

## [1.1.0] - 2026-10-27

### Added
- **Optional customer PIN** (4–8 digits), set or changed from the kiosk user lookup. With a
  PIN, buying on the tab, looking up the balance/history and self-marking it paid all ask
  for the PIN. Stored only as Argon2id (64 MiB, 3 passes, 4 lanes, random salt) over
  HMAC-SHA256 with a 256-bit pepper kept outside the database (`data/pin_pepper.key`, or
  the `PIN_PEPPER` env var), so neither staff nor a copy of the database or its backups
  reveals a PIN. Five wrong PINs lock the account for 15 minutes. Staff can remove a
  forgotten PIN ("Reset PIN" on Customers), but only after the balance is paid. An admin
  token left in a kiosk browser does not bypass the PIN. All PIN events are audited.
- **Self-scanning setting** (`kiosk_barcode_scanning`): the kiosk's "Scan barcode" field is
  now opt-in and **off by default**, also on existing installations. Turn it on under
  Settings.
- The cursor goes straight to the username field after Buy and User lookup (and to the
  PIN field when one is needed); **Esc** closes the open dialog (order confirmation,
  lookup, ...) or the cart.
- **"Forgot your PIN?"** under every PIN field explains what to do: pay the outstanding
  balance at the counter and tell the staff. Once staff have confirmed the payment (Reset
  payment) they remove the PIN (Reset PIN), and the customer can set a new one.

### Removed
- **High-traffic mode** (`docker-compose.high-traffic.yml`, `HIGH_TRAFFIC=1` in
  `compose.sh`, the load-balancing nginx configs, PostgreSQL support, the Redis cache and
  `backend/migrate_database.py`). The app runs as one FastAPI backend with SQLite again;
  scaling will come back later as a separate microservice design. `psycopg` and `redis`
  are no longer dependencies, and `DATABASE_URL` / `REDIS_URL` are ignored.

### Fixed
- "User lookup" no longer also opens the cart behind the lookup dialog.

### Upgrade notes
- Back up `data/pin_pepper.key` together with the database. Without it, stored PINs no
  longer match and staff have to reset them.
- New dependency: `argon2-cffi` 25.1.0.
- If you ran high-traffic mode, copy the data back to SQLite **before** upgrading, while
  still on v1.0.36 (stop writes and back up both databases first):
  `HIGH_TRAFFIC=1 ./compose.sh run --rm --no-deps backend python migrate_database.py
  --source "$DATABASE_URL" --target sqlite:////app/data/kiosk.db --replace-target`.
  v1.1.0 only reads `data/kiosk.db`.

### Tests
- Backend: 73 tests (new: peppered Argon2id storage, PIN on lookup/order/self-payment,
  lockout and unlock, change needs the current PIN, admin reset only when paid, barcode
  setting default; the PostgreSQL copy test went with high-traffic mode). E2E: 47 steps
  (focus, Esc, set PIN, "Forgot your PIN?" help, PIN on lookup and checkout incl. a
  wrong PIN, admin reset after payment, self-scanning off by default) on Node 24.22.1.
  Ruff, mypy and JavaScript syntax pass.

## [1.0.36] - 2026-10-25

### Security
- Node.js October 2026 security release (CVE-2026-105482, -105483, -106069, -111497 and
  others): the running app is **not affected**, because neither image contains Node.js
  (backend is Python, frontend is nginx). Node is only used by CI and the E2E harness,
  where CI ran Node 20, which is end-of-life and not patched. CI now uses Node 24 LTS
  (`check-latest`) and fails if it gets anything older than 24.22.1. `tests/e2e` declares
  `engines.node >= 24.22.1`.

### Tests
- E2E: 41 steps pass on Node 24.22.1; backend 68 tests unchanged.

## [1.0.35] - 2026-10-23

### Security
- Changing a user's password now signs out that user's existing sessions (tokens carry a
  fingerprint of the password hash). After upgrading, every admin signs in once again.
- Login no longer reveals which admin usernames exist: an unknown username costs the same
  password-hash check as a wrong password.
- New customer usernames created at the kiosk are limited to 64 characters and may not
  contain control or invisible characters (e.g. zero-width spaces), so a new name cannot
  pass itself off as an existing customer in the admin panel. Usernames are Unicode
  normalized (NFC). Existing customers are unaffected.
- The username suggestions treat `%` and `_` literally, so they no longer list customers
  without a real prefix.
- Product prices and special prices can no longer be negative.
- The in-memory login rate limiter prunes stale entries, so many failing IP addresses
  cannot grow it without bound.
- nginx no longer reveals its version (`server_tokens off`).
- The backend warns at startup when `SECRET_KEY` is shorter than 32 characters.

### Tests
- New security regression tests: every API route that is not public by design rejects
  missing, malformed, forged, unsigned (`alg: none`), expired and unknown-user tokens with
  401; plus tests for the fixes above. Backend: 68 tests. pip-audit and npm audit report
  no known vulnerabilities.

## [1.0.34] - 2026-10-23

### Changed
- Dependency updates (Dependabot #31, #32, #33):
  - backend: FastAPI 0.143.0 -> 0.149.0, SQLAlchemy 2.1.4 -> 2.1.5,
    pydantic-settings 2.15.0 -> 2.16.0;
  - backend dev tools: httpx2 2.13.1 -> 2.15.1, Ruff 0.17.0 -> 0.17.1;
  - e2e: Playwright 1.64.0 -> 1.64.1.
- No code changes were needed for any of the three.

### Tests
- With all three updates on top of 1.0.33: backend 62 tests, E2E 41 steps (Playwright
  1.64.1), Ruff 0.17.1 and mypy pass on Python 3.12 with the pinned requirements. The
  Docker + TLS smoke job runs in CI.

## [1.0.33] - 2026-10-23

### Fixed
- The footer showed "Kiosk dev" and no commit for images built with a plain
  `docker compose up --build`. Both images now take the release info from the checkout
  when no `APP_VERSION` / `GIT_COMMIT` build args are given: the newest CHANGELOG.md version
  and the checked-out commit (read from `.git`, no git needed in the image). The admin
  System page's backend version uses the same source (`scripts/release-info.sh`).

### Tests
- Backend: 62 tests (new: release info file and env precedence). The Docker + TLS smoke job
  now builds without version build args and checks that the footer and the System page
  both report the CHANGELOG version and the checked-out commit. E2E 41 steps, Ruff, mypy,
  JavaScript syntax and actionlint pass.

## [1.0.32] - 2026-10-22

### Added
- **Idle reset**: after `kiosk_idle_seconds` without a touch (default 90, `0` = off) the
  kiosk shows a 10-second "Still there?" warning, then clears the cart and closes open
  dialogs, so the next customer never sees the previous cart, balance or history.
- **Audit log** (admin "Audit log" page, `GET /api/audit`): who marked orders paid or
  cancelled, reset or self-marked payments (actor `kiosk`), created/changed/deleted
  products (field-by-field old -> new), restocked, changed settings or users (never
  passwords), and took or downloaded backups. Written in the same transaction as the change.
- **Low-stock alerts per product**: `low_stock_threshold` (default 5) on every product. The
  dashboard "Restock needed" list, stock colouring, kiosk low-stock label and a new
  `restock_needed` CSV section use it.
- **Restock log with purchase price**: "Restock" on the dashboard and products page records
  quantity, purchase price per unit and a note (`POST /api/products/{id}/restock`), keeps a
  delivery history and updates the product's purchase price. Orders snapshot the purchase
  price per line, and Reports gets a margins panel (today/week/month/all time) plus
  `margins` and cost-value data in the CSV export. The dashboard shows this month's margin.
- **Time-limited specials**: optional start/end dates on a weekly special; it switches
  itself on and off (`special_active` in the product API). The admin list marks specials
  as active, scheduled or ended.
- **Automatic database backups** (SQLite): a consistent `VACUUM INTO` copy in
  `data/backups/` every `backup_interval_hours` (default 24, `0` = off), keeping the newest
  `backup_keep` (default 7), plus "Back up now" and downloads on the System page.
- **System page**: backend and frontend version/commit (warns when they differ), uptime,
  database size, product/customer/order counts, last change and backups. The backend image
  now gets the same `APP_VERSION`/`GIT_COMMIT` build args as the frontend.
- **Buy again**: the kiosk user lookup lists the customer's most-bought products (top 5,
  active, non-cancelled orders) as one-tap buttons that add to the cart.
- New columns are added to existing databases on startup for SQLite and PostgreSQL.

### Security
- Purchase prices are staff-only: public product endpoints return `cost_price: null`
  unless an admin token is sent, and the Redis cache never stores or serves
  authenticated responses.

### Fixed
- Admin pages no longer overwrite the page you switched to when a previous page finishes
  loading late (e.g. saving a product and immediately opening the dashboard).
- Browser demo: removing a product image no longer deletes the whole product.

### Tests
- Backend: 61 tests (cost-price privacy, thresholds, restocks, margins, scheduled specials,
  audit entries, favorites, backups and pruning, scheduler, system status, column
  migration). E2E: 41 steps (buy again, idle warning and reset, threshold, restock,
  scheduled special, margins, audit filter, backup create and download, new settings), no
  unexpected console errors. Ruff, mypy and JavaScript syntax pass; agent skill copies
  verified identical. The Docker + TLS smoke job runs in CI.

## [1.0.31] - 2026-10-21

### Added
- Footer on every page showing the running release and commit (e.g. `Kiosk v1.0.31 · commit
  4f2a9c1`), with a **Changelog** button that opens this file in a dialog.
- The frontend image writes `version.json` from the `APP_VERSION` / `GIT_COMMIT` build args
  (set by the release workflow, `compose.sh`, and `build-offline.sh`) and ships `CHANGELOG.md`
  via a named `repo` build context. The GitHub Pages demo gets both at deploy time.
- `publish-images.yml` now creates the GitHub Release automatically once both images are
  published, using the tag's CHANGELOG.md section as release notes plus a "Full Changelog"
  compare link. `AGENTS.md` and the `kiosk-release` skill no longer ask for a manual release.
- New `release.yml` workflow: when CI on `main` succeeds and the newest CHANGELOG.md version
  has no tag yet, it creates the `vX.Y.Z` tag on the tested commit and calls
  `publish-images.yml` (now also a reusable workflow) to publish the GHCR images and the
  GitHub Release. Releasing is now just bumping CHANGELOG.md on `main`.

### Tests
- E2E checks the footer and the changelog dialog; the Docker + TLS smoke job checks that
  `version.json` carries the commit and `CHANGELOG.md` is served. All backend tests (49),
  E2E (32 steps, no unexpected console errors), Ruff, mypy, and JavaScript syntax pass.

## [1.0.30] - 2026-10-21

### Fixed
- Added an inline SVG favicon, so browsers and kiosks no longer request a missing
  `/favicon.ico` (404) on every load. Uses a `data:` URI, which the existing CSP allows.

### Changed
- The e2e harness now fails on unexpected browser console/page errors (only the two
  intentional 403/404 steps are allowlisted) and logs the URL of each failed request.
- The HTTPS smoke test no longer ignores favicon errors.
- `AGENTS.md` and the `kiosk-testing` skill document the console-error gate.

### Tests
- All backend tests (49), E2E (31 steps, no unexpected console errors), Ruff, mypy, and
  JavaScript syntax pass on the Python 3.12 `.venv` with pinned requirements; agent skill
  copies verified identical. The Docker + TLS smoke job runs in CI.

## [1.0.29] - 2026-10-21

### Added
- Optional customer self-service payment (`customer_self_service_payment` setting, off by
  default). When an admin enables it, the kiosk lookup shows "I have paid everything",
  which marks all of that customer's pending orders as paid via
  `POST /api/customers/{username}/self-mark-paid` (403 while disabled). The admin setting
  warns that this does not verify identity or payment. Mirrored in the browser demo.

### Changed
- Sales reports, leaderboards, daily sales, and CSV export now use the payment date
  (`completed_at`, falling back to `created_at`) instead of the order date.
- Dashboard and insight periods are bounded calendar periods: today, Monday-start week,
  and calendar month (previously rolling 7/30 days for week/month), so future-dated
  payments no longer leak into the current period.
- The `kiosk-release` agent skill now asks for the working agent's own co-author trailer
  instead of always using the Copilot one.

### Tests
- All backend tests (49), E2E (31 steps), Ruff, mypy, and JavaScript syntax pass;
  agent skill copies verified identical.
  The Docker + TLS smoke job runs in CI (no local Docker daemon).

## [1.0.28] - 2026-10-11

### Added
- Added an opt-in high-traffic Docker Compose mode with PostgreSQL, Redis caching,
  a TLS Nginx load balancer, and scalable frontend/API replicas. SQLite remains the
  default deployment.
- Added guarded SQLite ↔ PostgreSQL data-copy tooling and documented switching
  between deployment modes.
- Updated the architecture diagram and sales presentation to compare both modes.

### Tests
- All backend tests (47), E2E (29 steps), Ruff, mypy, JavaScript syntax, both
  Compose configurations, database-copy regression checks, and architecture/PDF
  validations pass.

## [1.0.27] - 2026-10-11

### Added
- Admin Reports now exports a UTF-8 CSV containing paid sales summaries, daily sales,
  per-customer outstanding balances, product inventory and stock value, customer/product
  rankings, and the latest payment. CSV export is also supported by the browser demo.

### Tests
- All backend tests (46), E2E (29 steps), Ruff, mypy, JavaScript syntax, and CSV content,
  authorization, and download checks pass.

## [1.0.26] - 2026-10-11

### Added
- Added synchronized `kiosk-development`, `kiosk-testing`, and `kiosk-release` agent skills
  for GitHub Copilot, Claude Code, and portable `.agents/skills/` consumers.
- Documented the skill locations and synchronization rule in `AGENTS.md`.

### Tests
- Verified skill frontmatter, required skill files, and identical copies across agent
  directories; backend tests (45), Ruff, mypy, JavaScript syntax, and E2E (28 steps) pass.

## [1.0.25] - 2026-10-11

### Changed
- The README now links to the sales presentation as a PDF, while retaining a separate link
  to the interactive HTML version.

### Added
- Added an eight-page PDF export of the sales presentation to `docs/`.

### Tests
- PDF metadata, eight-page count, and extracted slide text verified; backend tests (45),
  Ruff, mypy, JavaScript syntax, and E2E (28 steps) pass.

## [1.0.24] - 2026-10-11

### Changed
- Expanded the README with the architecture visual and direct links to the editable
  diagram and product presentation.

### Added
- Added a standalone eight-slide sales presentation in `docs/kiosk-sales-presentation.html`,
  with keyboard navigation and print-to-PDF styling.
- Added a polished SVG architecture visual alongside the editable draw.io source.

### Tests
- Presentation HTML structure and assets, embedded JavaScript syntax, and SVG XML
  validated; the slide deck rendered successfully in headless Chromium.

## [1.0.23] - 2026-10-11

### Added
- **Barcode shopping** — products support multiple unique barcodes. Staff can scan or enter
  barcode aliases while creating or editing a product, and shoppers can scan a code to add
  the matching active product to their cart. The API, GitHub Pages demo, and kiosk share
  the same lookup behavior.
- Added a detailed draw.io architecture diagram at `docs/kiosk-architecture.drawio`.
- Added the repository `kiosk-release` skill to guide validation, commits, CI, releases,
  and container image publishing.

### Tests
- All backend tests (45), the full e2e suite (28 steps), ruff, mypy, and JavaScript syntax
  validation pass.

## [1.0.22] - 2026-10-11

### Fixed
- **Least-privilege CI token permissions** — restricted each CI job's `GITHUB_TOKEN` to
  `contents: read`, addressing all three CodeQL workflow-permissions alerts.

### Changed
- Updated backend runtime dependencies to FastAPI 0.142.2 and SQLAlchemy 2.1.3.
- Updated development tools to Ruff 0.16.10 and mypy 2.4.0.

### Tests
- All backend tests (44), the full e2e suite (26 steps), Docker + TLS smoke, ruff,
  mypy, and JS syntax validation pass.

## [1.0.21] - 2026-10-11

### Added
- **Customer and product insights** — Reports now rank the top customers by paid spend and
  the most purchased products by units sold for the current day, Monday-start week, and
  month. Reports also show the last customer to pay, and customer history includes
  payment-status counts plus the last payment and order details. The GitHub Pages demo
  mirrors the new report data.

### Tests
- All backend tests (44), the full e2e suite (26 steps), ruff, mypy, and JS syntax
  validation pass.

## [1.0.20] - 2026-10-08

### Fixed
- **Pydantic settings compatibility** — migrated `backend/config.py` from deprecated
  `class Config` usage to the supported `SettingsConfigDict` API, removing the warning
  raised under Pydantic v2 without changing runtime behavior.

### Tests
- All backend tests (43), the full e2e suite (26 steps), ruff, mypy, and JS syntax
  validation pass.

## [1.0.19] - 2026-10-07

### Fixed
- **Atomic stock deduction on checkout** — replaced the vulnerable read-then-decrement pattern in
  `backend/routers/orders.py::create_order` with a database-backed atomic stock update. This prevents
  two simultaneous purchases from overselling the final item and creating negative inventory.
- Added a regression test for concurrent checkout attempts to guard against repeated oversell races.

### Tests
- All backend tests (38), the full e2e suite (26 steps), ruff, mypy, and JS syntax validation pass.

## [1.0.18] - 2026-10-07

### Fixed
- **Checkout no longer blocks every second purchase** — regression introduced with the
  v1.0.13 payment due date. The `403` "previous order is still unpaid" guard in
  `backend/routers/orders.py::create_order` used to fire whenever the customer had a
  single `pending` order, so after one purchase a customer could never buy again until
  the staff used *Reset payment* — even with **no due date configured** or one set days
  after the purchase. The guard now only fires when a store-wide `payment_due_date` is
  configured **and has already passed** while the customer still has an unpaid balance.
  With no due date (or one still in the future) the tab stays open and orders stack
  freely, as they did before v1.0.13; once the due date does pass, outstanding balances
  must be settled (or the admin moves/clears the date) before the next purchase.
  The 403 message now explains the cause: "The payment due date has passed and your
  previous order is still unpaid. Ask the staff to mark it as paid before you can buy again."
  Mirrored in `frontend/js/demo.js` for the GitHub Pages demo; the kiosk cart footer
  copy in `frontend/js/customer.js` was updated to match.

### Changed
- **AGENTS.md** business rules updated: unpaid-order block documented as overdue-only,
  *Reset payment* unblock list extended (settle individually, cancel, or move the due
  date forward).

### Tests
- All backend tests (42 — added `test_tab_stays_open_without_due_date`; the overdue-block
  and case-insensitive-block tests now set/clear a past `payment_due_date` around the
  blocked attempts), the full e2e suite (26 steps — the block step now makes the store
  overdue via the admin API first, plus a new "tab stays open without a due date" step
  covering the fix), ruff, mypy, and JS syntax validation pass.

## [1.0.17] - 2026-09-18

### Added
- **GitHub Pages live demo** (https://636b65.github.io/kiosk-app/): a new
  `frontend/js/demo.js` in-browser mock of the API plus a `.github/workflows/pages.yml`
  that deploys `frontend/` to GitHub Pages on every push touching `frontend/**`. The
  demo activates automatically on `*.github.io` hosts (or `?demo=1`) and seeds fresh
  products/categories/customers/orders on every load; admin login is `admin` /
  `demo-password123`. The mock stays a no-op in production and in the e2e suite.
- `frontend/.nojekyll` marker so Pages serves the static files as-is.

### Changed
- Dependency bumps (via Dependabot, merged as PRs #15, #17, #19–#21):
  - `sqlalchemy` `2.0.53` → `2.1.1` (backend prod). The 2.1 line adds
    `composite.column_template`, ORM pickling and `aliased()` fixes, and drops the
    deprecated underscore-separated extra names from the sdist metadata. The classic
    `Column(...)` models in `models.py` are unaffected.
  - `pyjwt` `2.14.0` → `2.15.1` (backend prod). Deeply nested payloads now raise
    `DecodeError` instead of leaking a raw `RecursionError`, JWK sets are parsed once per
    cache entry, and trailing Base64URL `=` padding is accepted.
  - `uvicorn[standard]` `0.53.0` → `0.54.0` (backend prod) — HTTP/2 response trailers and
    `103 Early Hints`, both still experimental and opt-in.
  - `httpx2` `2.13.0` → `2.13.1` (backend dev) — `Content-Length` from a file's remaining
    bytes, proxy TLS/`sni_hostname` handling, clean sync WebSocket shutdown.
  - `ruff` `0.16.7` → `0.16.9` (backend dev) — bug fixes and rule changes.
- GitHub Actions bumps in `.github/workflows/pages.yml` (PRs #15, #17, #19):
  `actions/configure-pages` `v5` → `v6` (Node 24), `actions/upload-pages-artifact` `v3` →
  `v5`, `actions/deploy-pages` `v4` → `v5` (Node 24).
- `pages.yml` now passes `include-hidden-files: true` to `upload-pages-artifact`. That
  action skips dotfiles from v4 onward, so without it the upload would silently drop the
  `.nojekyll` marker added in 1.0.17.

### Tests
- Full e2e suite (25 steps) still passes with `demo.js` wired into `index.html`; a
  Playwright smoke run against a static server with `?demo=1` verifies products, cart
  checkout, admin login/dashboard, customers, orders, and lookup suggestions with no JS
  errors.
- All backend tests (41), the full e2e suite (25 steps), ruff, mypy, and JS syntax
  validation pass against the updated dependency set, installed from the pinned
  `requirements.txt` / `requirements-dev.txt`.

## [1.0.16] - 2026-09-18

### Changed
- Dependency bumps (via Dependabot, merged as PRs #13–#14):
  - `uvicorn[standard]` `0.52.4` → `0.53.0` (backend prod).
  - `sqlalchemy` `2.0.52` → `2.0.53` (backend prod).
  - `pyjwt` `2.13.0` → `2.14.0` (backend prod — security hardening for HMAC key validation,
    JWKS redirect/rejection, and nested JWS/JWK parsing).
  - `httpx2` `2.12.0` → `2.13.0` (backend dev — TLS verification fixes, safer async cleanup).
  - `ruff` `0.16.6` → `0.16.7` (backend dev — bug fixes and performance).

### Tests
- All backend tests (41), the full e2e suite (25 steps), ruff, mypy, and JS syntax
  validation pass on the updated dependency set.

## [1.0.15] - 2026-09-16

### Changed
- Dependency bumps (via Dependabot, merged as PRs #9–#12):
  - `docker/build-push-action` `v6` → `v7` (`.github/workflows/publish-images.yml`).
  - `docker/setup-buildx-action` `v3` → `v4` (`.github/workflows/publish-images.yml`).
  - `docker/login-action` `v3` → `v4` (`.github/workflows/publish-images.yml`).
  - `playwright` `^1.62.1` → `^1.63.0` (`tests/e2e`).

### Tests
- All backend tests (41), the full e2e suite (25 steps), ruff, mypy, and JS syntax
  validation pass on the updated dependency set.

## [1.0.14] - 2026-09-16

### Added
- **`AGENTS.md`** with contributor/AI-agent guidance: quick commands (tests, lint, mypy,
  e2e), architecture and layout, business rules (unpaid-order block, due-date, weekly
  specials), backend/frontend conventions, config/env vars, release process, and the known
  e2e/testing gotchas. Cloning the repo is now enough to spin up development and releases.
- Minor: refreshed CI + e2e reporting so a failing step keeps the assertion detail.

### Tests
- All backend tests (41), the full e2e suite (24 steps), ruff, mypy, and JS syntax
  validation pass.

## [1.0.13] - 2026-09-16

### Added
- **Store-wide payment due date** (`backend/due_dates.py`, `backend/routers/orders.py`,
  `backend/routers/settings.py`). A new `payment_due_date` setting (an ISO date, e.g.
  `2026-10-15`) sets the date by which outstanding balances must be paid. While it is
  set, a new order's `due_date` column is stamped with that date; the setting is empty
  by default, meaning orders have **no end date**.
  - Customers with **any unpaid order** are blocked from placing a new order until their
    balance is settled (`403` at checkout).
  - Admin can set/clear the due date on the Settings page (empty = no end date) and see
    the next due date in the customer modal.
  - Kiosk checkout confirmation shows a "Next payment due" reminder when a balance exists
    and a due date is configured.
- **Per-user purchase statistics** (`backend/routers/customers.py`, `backend/schemas.py`,
  `frontend/js/app.js`, `frontend/js/admin.js`). Each customer now receives:
  - `avg_orders_per_month` and `busiest_day` (weekday name).
  - `orders_per_month` (list of `{month, orders}`) and `orders_by_weekday` (list of
    `{day, orders}`, Monday–Sunday order).
  - `next_due_date` computed from the current balance.
  Admin: customers table shows **Orders/mo** and **Busiest day** columns; the per-user
  modal now displays all extended stats and the next due date. Kiosk lookup and
  order-complete confirmation both show the due date when a balance is outstanding.
- **Due date column on orders** (`backend/models.py`, `frontend/js/admin.js`).
  The admin Orders table now includes a **Due** column; overdue pending orders are
  highlighted in red with a ⚠ indicator.
- **Database migration** (`backend/migrations.py`). Adds `due_date` column to the
  `orders` table (nullable, backfilled from the configured `payment_due_date` if any,
  otherwise left empty).
- **Unit tests for due-date parsing** (`backend/tests/test_due_dates.py`). Covers
  empty/invalid values (→ no due date), ISO date parsing, and end-of-day due time.

### Tests
- Existing tests adapted to the new single-pending-order business rule; several tests
  now explicitly reset a customer's payment between purchases where two pending orders
  were previously required.
- New backend tests: `test_due_date_absent_by_default`,
  `test_checkout_blocked_until_marked_paid`,
  `test_cancel_preserves_previous_state`, `test_payment_due_date_setting_honored`,
  `test_customer_monthly_and_weekday_stats`, `test_summary_exposes_next_due_date`, and
  all `test_due_dates.py` unit tests.
- e2e: the second kiosk buy now asserts the unpaid-checkout block toast; the admin
  customers-table balance assertion tracks the new Orders/mo + Busiest day columns; a
  new step verifies a customer can buy again once the admin resets their payment.
- All backend tests (41), the full e2e suite (24 steps), ruff, mypy, and JS syntax
  validation pass.

## [1.0.12] - 2026-09-08

### Added
- **User-lookup autocomplete** (kiosk): while typing a username in the
  "Payment lookup" modal, matching existing customer usernames are suggested
  (debounced 180 ms) and can be picked with a click.
  - New public endpoint `GET /api/customers/suggest?q=<prefix>&limit=8`
    (`backend/routers/customers.py`): returns existing usernames that start
    with the typed prefix (case-insensitive, ordered, capped at 20). It returns
    **only usernames** — never balances/history — and an empty query returns
    nothing, so the kiosk can't dump the customer list.
  - Frontend: `Kiosk.suggestLookup` / `pickLookup` (`frontend/js/customer.js`),
    new `data-action-input="kiosk-lookup-suggest"` and
    `data-action="kiosk-lookup-pick"` handlers (`frontend/js/handlers.js`),
    suggestion dropdown styling (`frontend/css/styles.css`).
  - This only applies to the lookup modal; the checkout username field is
    unchanged.
- **Lookup right after buying** (kiosk): the order-complete confirmation now
  offers a "**Look up user**" button that opens the (autocompleting) user
  lookup, so a customer can type their username and check their balance/history
  immediately after checking out. The "New Order" button is unchanged.

### Tests
- Backend: `test_customer_suggest_prefix` verifies prefix matching,
  case-insensitivity, empty-result, empty-query and `limit` behaviour.
- e2e: new steps verify typing a prefix shows an `alice` suggestion and that
  clicking it opens the customer history, and that "Look up user" from the
  order-complete modal opens the lookup and shows history after buying.

All backend tests (30), ruff, mypy, and the full e2e suite (24 steps) pass.

## [1.0.11] - 2026-09-08

### Security (pen-test follow-up)
- **Critical: order quantity abuse fixed** (`backend/routers/orders.py`,
  `backend/schemas.py`). `POST /api/orders` is unauthenticated (kiosk checkout)
  and accepted **negative or zero** quantities — the stock check only rejected
  quantities exceeding available stock. A customer could submit `quantity: -50`
  to drive line totals negative (wiping their own or anyone's balance) and to
  **inflate product stock** (`stock -= -50`). Quantities are now validated at
  the schema layer: must be `>= 1` and `<= 1000`, and an order is capped at 50
  line items with notes limited to 500 chars.
- **High: backend port no longer exposed on the host network**
  (`docker-compose.yml`). The backend was published as `8000:8000`, i.e.
  reachable from any LAN machine, bypassing nginx's security headers (CSP/HSTS)
  and letting attackers hammer admin login / API without the reverse proxy.
  It now binds to `127.0.0.1:8000:8000` (loopback only); the frontend still
  proxies `/api/` to it over Docker's internal network.
- **Medium: login rate limiter no longer trusts a spoofed `X-Forwarded-For`**
  (`backend/routers/auth.py`). The limiter keyed on the *first* header hop,
  which the client controls, so an attacker could reset the lockout by changing
  the header. It now keys on the **last** hop — the real client IP that nginx
  appends via `$proxy_add_x_forwarded_for` — making the 5-attempt/15-minute
  lockout effective.
- **Medium: minimum password length enforced** (`backend/schemas.py`,
  `backend/seed.py`). Admin-created users and password changes now require >= 8
  characters (422 otherwise). The initial `admin` bootstrap rejects a too-short
  `ADMIN_PASSWORD` (< 8 chars) and falls back to a generated random password
  instead of silently using a weak one.
- **Defense**: nginx `client_max_body_size 6m` set on the HTTPS server
  (`frontend/nginx.conf`) so oversized request bodies (a memory/disk exhaust
  vector via the public proxy) are rejected at the edge.

### Tests
- New backend regression tests: spoofed `X-Forwarded-For` does not defeat the
  rate limiter; negative/zero/oversized quantities are rejected without side
  effects (stock intact, no phantom customer); oversized order item lists are
  rejected; short passwords are rejected on create and update.

All backend API tests, ruff, and mypy pass.

## [1.0.10] - 2026-09-06

### Changed
- **Strict CSP restored without breaking the UI** (fixes the 1.0.9 trade-off).
  In 1.0.9 the Content-Security-Policy in `frontend/nginx.conf` was relaxed to
  `script-src 'self' 'unsafe-inline'` because the frontend used inline
  `onclick`/`oninput` attributes, which the earlier strict `script-src 'self'`
  policy (introduced in 1.0.8) silently blocked — making every Settings save and
  kiosk/Admin button appear dead.
  - The UI no longer uses inline event handlers at all. A new
    `frontend/js/handlers.js` module registers the handlers behind external,
    delegated data-attributes (`data-action` for clicks, `data-action-input` for
    typing) and dispatches them to the relevant object (`Modal`, `Kiosk`,
    `Admin`). All inline `onclick`/`oninput` handlers in `admin.js` and
    `customer.js` were converted.
  - `frontend/nginx.conf` now serves the original strict policy again
    (`script-src 'self'` with **no** `unsafe-inline`), keeping the XSS hardening
    while the app remains fully operable. The debug panel also starts collapsed
    (FAB only) so it never overlaps the kiosk checkout.
  - `tests/e2e/https-smoke.js` keeps its strict-CSP assertion (no
    `unsafe-inline`), which now passes legitimately. The Docker + TLS smoke test
    and the full e2e suite pass with the strict policy.

All backend API tests and end-to-end browser tests pass.

## [1.0.9] - 2026-09-06

### Added
- **Admin-toggleable Debug / verbose mode** (`frontend/js/debug.js`): admins can
  enable 🐞 Debug mode in **Settings**, which is persisted as a
  `debug_mode` setting and applies to every screen (customer kiosk and admin).
  When enabled, a collapsible floating panel shows:
  - page load times: `DOMContentLoaded`, `Load`, First Contentful Paint;
  - per-route render times for the current SPA page;
  - a live log of every API request (time, method, path, status, duration)
    with slow/failed calls highlighted;
  - JS heap memory usage and DOM node count;
  - network statistics (resource count, transferred bytes, images loaded).
  - The flag is read once at startup and re-polled every 15 s so all connected
    kiosk screens pick up a change without a reload. Only admins can toggle it
    (`PUT /api/settings/debug_mode` requires an authenticated session); the
    value itself is served with the public settings payload. Route rendering in
    `frontend/js/app.js` is measured via `debug.js`.

### Fixed
- **CSP regression that disabled the admin and kiosk UI** (`frontend/nginx.conf`):
  1.0.8 shipped `Content-Security-Policy` with `script-src 'self'` and **no**
  `unsafe-inline`, which blocked the frontend's inline `onclick`/`oninput`
  handlers. After a rebuild every inline-driven action silently stopped working:
  admin Settings could not be saved (store name, currency, debug toggle), and
  kiosk buttons such as "New Order" and modal "Cancel" after a user lookup did
  nothing. `script-src` now includes `'unsafe-inline'` (the rest of the policy
  is unchanged), restoring all inline event handlers. Verified end-to-end in a
  browser against the real backend (no CSP violations).

All backend API tests and end-to-end browser tests pass.

## [1.0.8] - 2026-09-05

### Changed
- **Replaced `python-jose` with `PyJWT`** (`backend/requirements.txt`): the
  jose library is effectively unmaintained upstream. Token creation and
  verification in `backend/security.py` now use `pyjwt==2.13.0`, and JWT
  `sub` claims are validated to be strings (a forged token with a non-string
  `sub` is rejected) — a genuine hardening caught by type checking.
- **Removed `datetime.utcnow()` deprecations**: new `backend/timeutil.py`
  provides `utcnow()` (UTC time as a naive datetime, matching how SQLite
  stores timestamps) and replaces the deprecated `datetime.utcnow()` in
  `models.py`, `security.py`, and the orders/customers/reports routers.
- **Linting + type checking added** (`backend/requirements-dev.txt`):
  - `ruff` configuration in `backend/pyproject.toml`; fixed findings
    (unused imports, `== True` comparisons, missing trailing newlines).
  - `mypy` configuration covering the pure-logic modules (`config`,
    `timeutil`, `schemas`, `security`, `seed`). Both run in CI.
  - Note: the SQLAlchemy models/routers use the classic 1.x `Column`/`Query`
    style which mypy cannot type-check cleanly; they are excluded pending a
    SQLAlchemy 2.0 `Mapped` migration (see `pyproject.toml`).
- **CSP hardening** (`frontend/nginx.conf`): `script-src` is now `'self'`
  with **no** `unsafe-inline`/`unsafe-eval` — inline script execution (the
  main XSS sink) is disabled. The frontend uses only external scripts.
  `style-src 'unsafe-inline'` is kept for now because the UI sets ~45 inline
  styles from JS templates; moving them to CSS classes is a follow-up.
  Inline bars for the confetti canvas were converted to CSSOM property
  assignments (`frontend/js/app.js`).
- **CI: Docker + TLS smoke test** (`.github/workflows/ci.yml`): builds and
  starts the real compose stack, verifies `nginx -t`, the self-signed cert is
  generated under `data/tls/`, HTTP 80 -> 301 -> HTTPS 443, the certificate is
  **not overwritten** on restart, and a new `tests/e2e/https-smoke.js` drives
  Chromium over HTTPS (CSP header, kiosk rendering, admin login).

All backend API tests and end-to-end browser tests pass.

## [1.0.7] - 2026-09-05

### Changed
- **HTTPS by default with self-signed certificate**:
  - The frontend now serves HTTPS on port **443** and redirects plain HTTP on
    port **80** to it (`301`). The host port mapping changed from `8080` to
    `80`/`443`.
  - On first start (`docker compose up --build`) a **self-signed certificate**
    is generated into `./data/tls/server.crt` + `server.key`
    (`openssl req -x509`, valid 10 years, bind-mounted to `/etc/nginx/certs`).
  - The certificate is **never overwritten** once it exists: replace it by
    dropping your own `server.crt`/`server.key` into `./data/tls/` and running
    `docker compose restart frontend` (e.g. a real CA-signed certificate).
  - `frontend/nginx.conf`: separate `443 ssl` server block, `Strict-Transport-
    Security` header added, `/api/` proxy sends `X-Forwarded-Proto: https`.
  - `frontend/Dockerfile`: installs `openssl`; new
    `docker-entrypoint.d/40-create-selfsigned-cert.sh` generates the cert on
    first boot only.
- **Backend CORS defaults** now allow `https://localhost` / `http://localhost`
  (and `127.0.0.1` equivalents) instead of the removed `:8080` origins.
- **Offline deployment**: `deploy-offline.sh` reports the new `https` URLs and
  preserves an existing `./data/tls` certificate across re-deploys.

All backend API tests and end-to-end browser tests pass.

## [1.0.6] - 2026-09-05

### Changed
- **Dependency updates (via Dependabot):**
  - `fastapi` 0.115.6 -> 0.141.1 (`backend/requirements.txt`)
  - `uvicorn[standard]` 0.34.0 -> 0.52.4 (`backend/requirements.txt`)
  - `sqlalchemy` 2.0.36 -> 2.0.52 (`backend/requirements.txt`)
  - `pydantic` 2.10.4 -> 2.13.5 (`backend/requirements.txt`)
  - `pydantic-settings` 2.7.0 -> 2.15.0 (`backend/requirements.txt`)
  - `bcrypt` 4.2.1 -> 5.0.0 (`backend/requirements.txt`)
  - `python-jose[cryptography]` 3.4.0 -> 3.5.0 (`backend/requirements.txt`)
  - `python-multipart` 0.0.31 -> 0.0.32 (`backend/requirements.txt`)
  - `pytest` 9.0.3 -> 9.1.1 (`backend/requirements-dev.txt`)
  - `httpx` 0.28.1 replaced by `httpx2` 2.12.0 (`backend/requirements-dev.txt`):
    starlette 1.x's `TestClient` now uses `httpx2` instead of `httpx`.
  - GitHub Actions: `actions/checkout` v4 -> v7, `actions/setup-python` v5 -> v7,
    `actions/setup-node` v4 -> v7, `docker/setup-qemu-action` v3 -> v4,
    `docker/metadata-action` v5 -> v6.
- **Pydantic V2 cleanup**: `backend/schemas.py` migrated from the deprecated
  class-based `Config` settings to `model_config = ConfigDict(...)`, removing the
  deprecation warnings that appear with pydantic 2.13.

All backend API tests and end-to-end browser tests pass with the updated
dependencies.

## [1.0.5] - 2026-09-05

### Security hardening

- **JWT signing key**: the app previously shipped with a hardcoded
  `SECRET_KEY` (`change-me-in-production`) that allowed anyone to forge valid
  admin tokens. `SECRET_KEY` is now read from the environment, and when unset a
  random key is generated at startup (existing sessions are then invalidated on
  restart). `docker-compose.yml` passes it through from the host environment,
  and empty values are rejected.
- **Default admin credentials removed**: the seed no longer creates the admin
  with the well-known `admin`/`admin123` password. The initial password is taken
  from `ADMIN_PASSWORD`, or a strong random password is generated and printed in
  the backend logs on first boot.
- **Deactivated users**: existing JTWs for a user who is later deactivated are
  now rejected immediately (previously the token stayed valid until expiry).
- **CORS**: the API no longer allows `allow_origins=["*"]` together with
  credentials; it is restricted to the kiosk origin (`http://localhost:8080`,
  configurable via `CORS_ORIGINS`).
- **Login rate limiting**: login endpoints now lock out a client IP after 5
  failed attempts for 15 minutes (HTTP 429 with `Retry-After`).
- **Image upload validation**: uploaded product images are verified against
  their file-signature magic bytes in addition to the declared `Content-Type`;
  disguised files (e.g. HTML/scripts sent as `image/png`) are rejected.
- **Security headers**: nginx now sends `Content-Security-Policy`,
  `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, and
  `Permissions-Policy`.

### Changed
- `backend/config.py`, `backend/seed.py`, `backend/security.py`,
  `backend/main.py`, `backend/routers/auth.py`, `backend/routers/products.py`,
  `docker-compose.yml`, `frontend/nginx.conf`.
- Tests updated (backend and e2e) to use the new admin bootstrap; new regression
  tests added for the security controls.

All backend API tests and end-to-end browser tests pass.

## [1.0.4] - 2026-09-05

### Added
- **Confetti on order completion**: the kiosk fires a confetti burst over the
  order-confirmation modal when a customer completes a purchase. The effect is
  a self-contained canvas animation (no external libraries, so the app remains
  fully offline-capable).

All backend API tests and end-to-end browser tests pass.

## [1.0.3] - 2026-09-05

### Added
- **Configurable store currency**: the admin picks the display currency in
  Settings (23 currencies supported, default **EUR**). All prices, cart totals,
  balances, reports, and dashboards render in the selected currency.
- **Product image uploads**:
  - Admins can upload a product photo (PNG/JPEG/WebP/GIF, max 5 MB) from the
    product form and remove it again.
  - Photos are stored on disk next to the database (`./data/product_images/`)
    in the existing bind mount, so they survive container rebuilds.
  - Products now expose an `image_url`; the kiosk and admin list show the photo
    (with a letter placeholder when none is set).
  - New endpoints: `POST /api/products/{id}/image` and
    `DELETE /api/products/{id}/image`; images are served under `/api/images/`.
- **Weekly specials**:
  - Admins can mark a product as a weekly special and set a special price.
  - Special products are listed at the **top of the shop** with a badge and the
    discounted price (original price struck through).
  - Carts and orders charge the special price; order lines, customer balances,
    and reports all reflect it.

### Changed
- Product API responses include `image_url`, `is_weekly_special`, and
  `special_price`. A startup migration adds the new columns to existing
  databases in place (see `backend/migrations.py`).
- Order pricing uses the effective (special) price of weekly-special products.

### Notes
- Existing databases are upgraded automatically on backend startup; no manual
  migration step is needed.

All backend API tests and end-to-end browser tests pass.

## [1.0.2] - 2026-09-03

### Added
- **GitHub Packages (GHCR) publishing pipeline** (`.github/workflows/publish-images.yml`):
  - Builds and publishes `ghcr.io/636b65/kiosk/backend` and
    `ghcr.io/636b65/kiosk/frontend` (linux/amd64) on every `v*` release tag.
  - Images are tagged with the SEMVER version (e.g. `1.0.2`) and `latest`.
  - `docker-compose.yml` continues to build from source; GHCR is an optional
    distribution channel.

## [1.0.1] - 2026-09-03

### Changed
- **Dependency updates (via Dependabot):**
  - `python-jose[cryptography]` 3.3.0 -> 3.4.0 (`backend/requirements.txt`)
  - `python-multipart` 0.0.20 -> 0.0.31 (`backend/requirements.txt`)
  - `pytest` 8.3.4 -> 9.0.3 (`backend/requirements-dev.txt`)

All backend API tests and end-to-end browser tests pass with the updated
dependencies.

## [1.0.0] - 2026-09-03

### Initial production release

Initial commit of the complete kiosk application.

#### Added
- **Backend (FastAPI + SQLAlchemy + SQLite):**
  - Product, category, order, customer, user, and setting models.
  - REST routers for auth, categories, products, orders, customers, reports,
    settings, and users.
  - JWT-based authentication with bcrypt password hashing.
  - Customer tab/credit model: orders are `pending` (add to a customer's
    balance) until marked `paid` or reset by an admin.
  - Customers are auto-created on first purchase; usernames are normalized to
    lowercase and deduplicated case-insensitively.
  - Automatic startup migrations (see `backend/migrations.py`) that upgrade an
    existing database in place.
  - Seed data: default admin (`admin`/`admin123`), store settings, sample
    products and categories.
- **Customer kiosk (vanilla JS + nginx):**
  - Browse products by category and search.
  - Cart with quantities and SEK total (no tax).
  - Checkout by username prompt with balance display.
  - "User lookup" showing balance, per-customer stats, and order history.
- **Admin panel:**
  - Dashboard with outstanding balance and sales stats.
  - Product/category/user management.
  - Orders view with status actions (mark paid / cancel) and item detail.
  - Customers view with balances, stats, monthly history, and reset payment.
  - Settings (store name, receipt footer).
- **Operations:**
  - Docker Compose setup (backend on 8000, nginx frontend on 8080).
  - Air-gapped deployment scripts (`build-offline.sh`, `deploy-offline.sh`)
    for shipping to offline machines.
  - `.gitignore` / `.dockerignore` files.
- **Testing / CI:**
  - Backend API tests with pytest + FastAPI TestClient
    (`backend/tests/test_api.py`).
  - End-to-end Playwright browser tests (`tests/e2e/e2e.js`).
  - GitHub Actions workflow (`.github/workflows/ci.yml`) running both suites on
    every push to `main` and on pull requests.

#### Changed
- None (initial release).

#### Fixed
- None (initial release).

#### Security notes
- Before shipping, change the default `SECRET_KEY` (in `docker-compose.yml`) and
  the default admin password.
