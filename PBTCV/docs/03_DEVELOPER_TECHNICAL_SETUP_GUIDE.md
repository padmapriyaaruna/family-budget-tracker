# Family Budget Tracker — Telegram Bot Integration
## 3. Developer Technical Document (End-to-End Setup & Operations)

### 3.1 Repository & File Inventory
| File | Purpose |
|---|---|
| [migrations/telegram_integration.sql](file:///c:/AntiGravity_Projects/PBTCV/migrations/telegram_integration.sql) | Standalone idempotent PostgreSQL DDL for Neon |
| [multi_user_database.py](file:///c:/AntiGravity_Projects/PBTCV/multi_user_database.py) | `_normalize_pg_urls()`, `_migrate_telegram_tables()`, `get_user_distinct_subcategories()`, and Telegram CRUD methods |
| [telegram_service.py](file:///c:/AntiGravity_Projects/PBTCV/telegram_service.py) | Telegram Bot API client, Gemini 2.5 Flash parser, allocation-scoped category prompts, and slot-filling state machine |
| [api.py](file:///c:/AntiGravity_Projects/PBTCV/api.py) | `/health`, `/api/telegram/status`, `/api/telegram/link-token`, `/api/telegram/unlink`, `/api/telegram-webhook` |
| [family_expense_tracker.py](file:///c:/AntiGravity_Projects/PBTCV/family_expense_tracker.py) | `_fetch_api_token()`, `_get_api_headers()`, `render_telegram_panel()`, dynamic custom subcategory support, and SplitEx landing-page entry |
| [splitex/](file:///c:/AntiGravity_Projects/PBTCV/splitex/__init__.py) | Isolated SplitEx module: `db.py` (`splitex_*` tables), `engine.py` (balances & `simplify_debts`), `ui.py` (Streamlit UI), `api.py` (`/api/splitex/*` FastAPI router), `telegram.py` (SplitEx Telegram flows) |
| [BudgetTrackerMobile/](file:///c:/AntiGravity_Projects/PBTCV/BudgetTrackerMobile/App.js) | Expo React Native app with custom subcategory support and isolated `SplitExAuthScreen`, `SplitExHomeScreen`, `SplitExGroupScreen`, and `splitexApi.js` |
| [requirements.txt](file:///c:/AntiGravity_Projects/PBTCV/requirements.txt) | Python dependencies (`pydantic>=2.0.0,<3.0.0`, `httpx>=0.27.0`, `google-genai>=1.0.0,<1.5.0`) |

---

### 3.2 Database Setup (Neon PostgreSQL)
`_migrate_telegram_tables()` runs automatically when `MultiUserDB()` initializes on API/Streamlit startup. To apply or verify manually in the **Neon SQL Editor**, run [migrations/telegram_integration.sql](file:///c:/AntiGravity_Projects/PBTCV/migrations/telegram_integration.sql):

```sql
ALTER TABLE public.users
    ADD COLUMN IF NOT EXISTS telegram_chat_id BIGINT UNIQUE;

CREATE TABLE IF NOT EXISTS public.telegram_link_tokens (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    expires_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS public.pending_expenses (
    chat_id BIGINT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES public.users(id),
    last_update_id BIGINT,
    amount NUMERIC,
    date TEXT,
    category TEXT,
    subcategory TEXT,
    payment_mode TEXT,
    payment_details TEXT,
    comment TEXT,
    awaiting_field TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE public.pending_expenses
    ADD COLUMN IF NOT EXISTS subcategory TEXT;
ALTER TABLE public.pending_expenses
    ADD COLUMN IF NOT EXISTS payment_mode TEXT;
```

---

### 3.3 Environment Variables Configuration

#### A. Render API Service (`family-budget-api-seyi`)
| Variable | Required | Description |
|---|---|---|
| `DATABASE_URL` | Yes | Neon PostgreSQL connection string |
| `JWT_SECRET_KEY` | Yes | Secret key used to sign/verify JWT tokens |
| `TELEGRAM_BOT_TOKEN` | Yes | Bot token from `@BotFather` |
| `TELEGRAM_WEBHOOK_SECRET` | Yes | Random secret string sent in `X-Telegram-Bot-Api-Secret-Token` |
| `GEMINI_API_KEY` | Yes | Google AI Studio key for `gemini-2.5-flash` |
| `ALLOWED_ORIGINS` | Optional | `*` or comma-separated origins |

#### B. Render Streamlit Service (`family-budget-tracker`)
| Variable | Required | Description |
|---|---|---|
| `DATABASE_URL` | Yes | Neon PostgreSQL connection string |
| `GEMINI_API_KEY` | Yes | Google AI Studio key for in-app chatbot |
| `APP_BASE_URL` | Optional | Public Streamlit URL for SplitEx WhatsApp invite links (defaults to `https://family-budget-tracker.onrender.com`) |
| `API_BASE_URL` | Optional | Defaults to `https://family-budget-api-seyi.onrender.com` |
| `JWT_SECRET_KEY` | Optional | If shared with API, allows minting JWT without re-prompting password |

---

### 3.4 Python Dependencies (`requirements.txt`)
Key dependency constraints verified with `pip install --dry-run -r requirements.txt`:
- `fastapi==0.104.1` (requires `anyio<4.0.0`, compatible with Pydantic v2)
- `pydantic>=2.0.0,<3.0.0` (required by `google-genai`)
- `google-genai>=1.0.0,<1.5.0` (avoids `websockets>=15` / `anyio>=4` conflict with FastAPI 0.104.1)
- `httpx>=0.27.0`
- `psycopg2-binary>=2.9.9` & `sqlalchemy>=2.0.0`

---

### 3.5 Telegram Webhook Registration
Run once (or whenever the API domain or `TELEGRAM_WEBHOOK_SECRET` changes):

```bash
curl -X POST "https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/setWebhook" \
  -d "url=https://family-budget-api-seyi.onrender.com/api/telegram-webhook" \
  -d "secret_token=<TELEGRAM_WEBHOOK_SECRET>"
```

Verify webhook status:
```bash
curl "https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/getWebhookInfo"
```

---

### 3.6 API Endpoint Reference
| Method & Path | Auth | Purpose |
|---|---|---|
| `GET /health` | None | Returns `200 {"status": "ok"}` without DB query (for keep-alive) |
| `GET /api/telegram/status` | Bearer JWT | Returns `{"connected": bool, "telegram_chat_id": int \| null}` |
| `POST /api/telegram/link-token` | Bearer JWT | Generates 10-min token and returns `{"deep_link": "https://t.me/<bot>?start=<token>"}` |
| `POST /api/telegram/unlink` | Bearer JWT | Clears `users.telegram_chat_id` and `pending_expenses` for current user |
| `POST /api/telegram-webhook` | `X-Telegram-Bot-Api-Secret-Token` | Processes `/start`, `/whoami`, `/cancel`, `/reset`, `/ask`, insight queries, text expenses, and `callback_query` |

---

### 3.7 Local Development & Verification Commands
1. **Syntax check:**
   ```powershell
   python -m py_compile multi_user_database.py telegram_service.py api.py family_expense_tracker.py
   ```
2. **Run local API server:**
   ```powershell
   python api.py
   ```
3. **Run local Streamlit app:**
   ```powershell
   streamlit run streamlit_app.py
   ```
4. **Verify Render API health:**
   ```powershell
   curl https://family-budget-api-seyi.onrender.com/health
   ```

---

### 3.8 Troubleshooting Playbook
- **`No module named 'psycopg'`:** Ensure `multi_user_database.py` uses `_normalize_pg_urls()` so SQLAlchemy receives `postgresql+psycopg2://`.
- **`ResolutionImpossible` during Render build:** Ensure `pydantic>=2.0.0,<3.0.0` and `google-genai>=1.0.0,<1.5.0` in `requirements.txt`.
- **`Could not authenticate with API` in Streamlit:** Confirm `family-budget-api-seyi` is awake (`/health` returns `{"status": "ok"}`) and `_fetch_api_token()` reads `data["data"]["token"]` from `/api/auth/login`.
- **`t.me` link unreachable in browser:** ISP/network block on `t.me`; open Telegram directly, search `@bdgttrac_bot`, and send the `/start <token>` command shown in the Streamlit UI.
- **Bot stuck mid-expense or wrong choice selected:** Tap **⬅️ Back** to change the previous field, tap **❌ Cancel** (or send `/cancel`, `/reset`, `cancel`, or `reset`) in Telegram to clear `pending_expenses` and start fresh.


---

### 3.9 Balance Sheet Endpoint & Mobile Screen Reference
- **Endpoint:** `GET /api/balance-sheet/{user_id}` (requires `Authorization: Bearer <jwt_token>`). Returns `{ status, data: { is_admin, members: [{ user_id, full_name, role, relationship, is_self, years: { "YYYY": [{ month, allocated, spent, balance }] } }] } }`.
- **Files Updated:**
  - `multi_user_database.py` (`get_balance_sheet_data`, `get_household_balance_sheet`)
  - `api.py` (`GET /api/balance-sheet/{user_id}`)
  - `family_expense_tracker.py` (`📊 Balance Sheet` tab)
  - `BudgetTrackerMobile/src/screens/DashboardScreen.js`, `BudgetTrackerMobile/src/screens/SavingsScreen.js`

- **Spend Type Field:** `POST /api/expenses` and `PUT /api/expenses/{expense_id}` accept optional `spend_type` (`"Necessary"` or `"Unnecessary"`). `GET /api/expenses/{user_id}` and `MultiUserDB.get_all_expenses` / `get_expenses_with_ids` return `Spend_Type` / `spend_type`.
- **Telegram Flow:** `telegram_service.py` includes `spend_type` prompt after `payment_details` and saves it via `add_telegram_expense(..., spend_type=...)`.
- **Performance Note:** Avoid `st.cache_resource.clear()` in Streamlit mutation handlers so `get_database()` remains cached; `MultiUserDB._initialize_tables()` skips DDL/migrations on PostgreSQL once the latest schema columns/tables exist.
- **Balance Sheet Response Shape:** `GET /api/balance-sheet/{user_id}` returns `years["YYYY"] = { yearly_cumulative: [...], months: { "1": [...] } }` where each entry contains `{ category, allocated, spent, balance }`.
- **Telegram Confirmation Summary:** Includes `Remaining Balance (<Category>)` computed via `MultiUserDB.get_category_allocation_balance(user_id, category, year, month)`.
- **Endpoint:** `GET /api/expenses/payment-details/{user_id}` returns `{ status, data: [...] }` with the user's distinct saved payment details.
- **SplitEx Revamp Endpoints:**
  - `DELETE /api/splitex/groups/{group_id}` (Owner / SuperAdmin only)
  - `POST /api/splitex/groups/{group_id}/freeze` (`{ is_frozen }`, Owner / Co-Owner)
  - `PUT /api/splitex/groups/{group_id}/members/{member_id}/role` (`{ member_role: 'member'|'admin'|'co_owner' }`)
  - `PUT /api/splitex/auth/upi` (`{ upi_id }`)
  - `POST /api/splitex/groups/{group_id}/settle-initiate` & `POST /api/splitex/groups/{group_id}/settle-verify` (`full` | `partial`)
- **Member Creation Payload:** `POST /api/splitex/groups/{group_id}/members` accepts `{ name, upi_id?, member_role? }` (`'member'` | `'admin'` | `'co_owner'`).
- **Telegram SplitEx Callbacks:** `splitex_payoff:<idx>`, `splitex_vfull:<idx>`, and `splitex_vpart:<idx>` handle payer offline initiation and receiver full/partial verification in `splitex/telegram.py`.
- **Reject Settlement Endpoint:** `POST /api/splitex/groups/{group_id}/settle-reject` (`{ from_id, to_id }`) cancels a pending settlement claim and re-enables **Settle Up** for the debtor.


---

### 3.10 React Web App (`web-react/`) & Side-by-Side Android APK Setup
- **React Web App (`web-react/`):**
  - Build locally: `Set-Location web-react; npm.cmd install; npm.cmd run build` (outputs `web-react/dist`, also optionally served by `api.py` at `/app`).
  - Render Static Site settings: Root Directory `web-react`, Build Command `npm install && npm run build`, Publish Directory `dist` (no new environment variables required; defaults to `https://family-budget-api-seyi.onrender.com`, overridable via `VITE_API_BASE_URL`).
- **Chatbot API Endpoint:** `POST /api/chatbot` (`{ query }`, requires `Authorization: Bearer <jwt_token>`) returns `{ status: "success", data: { reply } }`.
- **Side-by-Side Android APK (`BudgetTracker_react.apk`):**
  - `BudgetTrackerMobile/android/app/build.gradle`: `applicationId 'com.padmapriyae.BudgetTrackerMobile.react'` and release `outputFileName = "BudgetTracker_react.apk"`.
  - `BudgetTrackerMobile/android/app/src/main/res/values/strings.xml`: `app_name` set to `Family Budget Tracker (React)`.
  - Build command: `Set-Location BudgetTrackerMobile\android; .\gradlew.bat assembleRelease` -> outputs `BudgetTrackerMobile/android/app/build/outputs/apk/release/BudgetTracker_react.apk`.
- **SuperAdmin React Dashboard (`SuperAdminPanel.jsx`) & API Endpoints (`api.py`):**
  - `GET /api/admin/stats` (returns `total_households`, `active_households`, `total_users`, `total_admins`, `total_members`) and `GET /api/admin/households` (includes `admin_email`, `created_at`).
  - `POST /api/admin/households/{household_id}/members` (add member as SuperAdmin, returns `invite_token`).
  - `POST /api/admin/households/{household_id}/members/{member_id}/demote` (demote household admin to member).
  - `POST /api/admin/users/{user_id}/reset-password` (reset password and return new `invite_token`).
  - `POST /api/admin/impersonate` (verify SuperAdmin password and issue JWT for member impersonation with `↩️ Return to Super Admin` restore).
- **Family Admin Manage Members Tab (`BudgetDashboard.jsx` & `api.py`):**
  - Added `POST /api/households/{household_id}/members/{member_id}/reset-password` (for Family Admin & Super Admin) returning a new `invite_token`.
  - Added dedicated `Manage Members` tab (`#/manage-members`) for Family Admins with Add New Member (`Relationship` selector + copyable invite token), Current Family Members list (pending invite status + expandable token), Reset Password, and Delete Member confirmation modal.
- **Interactive Review Analytics Board (`ReviewAnalyticsBoard.jsx`):**
  - Removed the inline Household Members card from the `Review` tab and replaced it with a Recharts-powered interactive analytics board (`recharts` in `web-react/package.json`): KPI health strip (Liquidity, Net Savings Rate, Budget Utilization, Transactions), click-to-filter **Spending by Category** donut chart, **Allocated vs. Spent** grouped bar chart, **Daily / Cumulative** spending velocity area chart, **Spend Type** & **Payment Mode** breakdowns, **Top Subcategories**, and an Excel-filtered **Allocation Health Matrix**.
- **FamiFi Mobile App (`BudgetTrackerMobile/`):**
  - App display name updated to **FamiFi** in `BudgetTrackerMobile/android/app/src/main/res/values/strings.xml` and `BudgetTrackerMobile/app.json`, while retaining `applicationId 'com.padmapriyae.BudgetTrackerMobile.react'` and `BudgetTracker_react.apk` for side-by-side Android installation.
  - Added `BudgetTrackerMobile/src/theme.js` and `BudgetTrackerMobile/src/screens/ReviewAnalyticsScreen.js` (registered in `BudgetTrackerMobile/App.js` and linked from `DashboardScreen.js`), plus `Reset Pwd` in `ViewFamilyMembersScreen.js`.
- **Bank Tracking & Bank Balance Endpoints (`api.py` & `web-react/`):**
  - `GET /api/banks` (returns master + custom banks) and `POST /api/banks` (`{ name }`, case-insensitive dedup).
  - `POST /api/income`, `POST /api/allocations`, and `PUT /api/allocations/{allocation_id}` accept optional `bank_id` and `bank_name` (auto-persisting new banks).
  - `GET /api/bank-balance/{user_id}?year=YYYY` and `POST /api/bank-balance/adjustments` (`{ user_id, year, bank_id, adjustment_type, amount, reason }`).
  - React components: `web-react/src/components/BankSelect.jsx` and `web-react/src/components/BankBalanceTab.jsx`.
- **Mobile & Telegram Bank Sync:**
  - `BudgetTrackerMobile/src/services/api.js`: Added `getBanks`, `createBank`, `getBankBalance`, `addBankAdjustment`.
  - `BudgetTrackerMobile/src/components/BankPickerModal.js`, `BudgetTrackerMobile/src/screens/BankBalanceScreen.js`, `AddIncomeScreen.js`, `AddAllocationScreen.js`, `DashboardScreen.js`, `App.js`.
  - `telegram_service.py`: `SUBCATEGORY_OPTIONS` and `_build_subcategory_options()` use the 16 global subcategories + custom entries from `subcategories`; `_get_payment_detail_options(db, user_id, limit=25)` returns strictly user-specific payment details (Allocation banks + `user_payment_details`).
- **Pre-filled Subcategories & User-Specific Payment Details:**
  - `multi_user_database.py`: `_init_subcategories_and_payment_details_seed()` creates and seeds `subcategories` (16 global defaults) and `user_payment_details` (email-keyed cards for `bossvino@gmail.com` and `padmapriyaaruna@gmail.com`); `_initialize_tables()` PostgreSQL fast-path checks both tables.
  - `GET /api/expenses/subcategories/{user_id}` delegates to `db.get_user_distinct_subcategories(user_id)`; `GET /api/expenses/payment-details/{user_id}` returns up to 100 user-scoped items from `db.get_user_distinct_payment_details(user_id, limit=100)`.
  - Updated `DEFAULT_SUBCATEGORIES` in `web-react/src/api/client.js`, `EXPENSE_SUBCATEGORIES` in `BudgetTrackerMobile/src/config.js`, and custom selection state in `web-react/src/components/BudgetDashboard.jsx`.
- **Streamlit Web Portal Parity (`family_expense_tracker.py`):**
  - Added Light/Dark theme toggle (`ui_theme`), `👛` page icon, `?tab=` query-param sync, 5-minute inactivity auto-logout, and SplitEx/Budget session isolation.
  - Added Bank selectors in Income & Allocations, `@st.dialog` modals for Allocation Edit/Delete & Expense Delete, `Payment Details` / `Spend Type` expense filters, Plotly Review Analytics Board, and the `🏦 Bank Balance` tab.
- **Reliability & Error-State Hardening (`web-react/`, `BudgetTrackerMobile/`, `api.py`):**
  - `BudgetDashboard.jsx` tracks `loadError`, preserves existing data on failed refreshes, and renders a prominent Retry banner instead of showing `"No data entered"` on API/network errors.
  - `BudgetTrackerMobile/src/services/api.js` (`timeout: 25000`), `App.js` (`setAuthExpiredHandler`), `DashboardScreen.js` (Retry + Sign Out controls), and `BankPickerModal.js` (self-fetching + fallback Indian banks) prevent infinite `"Loading..."` states and empty bank lists.
