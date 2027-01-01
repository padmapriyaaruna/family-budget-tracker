# Family Budget Tracker — Telegram Bot Integration
## 2. Detailed Developer Plan (Theoretical & Architectural Design)

### 2.1 System Components & Responsibilities
1. **Database Layer (`multi_user_database.py` + `migrations/telegram_integration.sql`)**
   - Manages PostgreSQL (`psycopg2` + SQLAlchemy `NullPool`) and SQLite (local dev/testing).
   - Computes period-scoped allocation spent amounts (`recalculate_allocation_spent`, `recalculate_all_allocations`, and live `get_all_allocations`) filtered by `(user_id, category, year, month)`.
   - Auto-migrates schema idempotently on startup (`_migrate_telegram_tables()`).
   - Persists short-lived link tokens and multi-turn conversation drafts (`pending_expenses`).
2. **Bot & AI Service (`telegram_service.py`)**
   - Stateless webhook processor backed by `pending_expenses` state in PostgreSQL.
   - Integrates with Telegram Bot API (`getMe`, `sendMessage`, `answerCallbackQuery`) via `httpx`.
   - Integrates with Google Gemini (`gemini-2.5-flash`) using structured JSON schema (`ParsedExpense`) for expense entry, and routes `/ask` or question-like prompts (`_is_insight_query`) to `ChatbotEngine` (`chatbot_engine.py`) for read-only SQL data insights scoped by `user_id`, `household_id`, and `role` (injecting the user's actual `categories` and `subcategories` into SQL generation so category names like `Personal` are filtered accurately).
3. **API Layer (`api.py` — FastAPI)**
   - Uses a thread-safe lazy DB wrapper (`_LazyDB`) warmed in a background thread on startup so Uvicorn binds `$PORT` immediately on Render without waiting for Neon cold starts.
   - Exposes JWT-protected endpoints for Streamlit (`/api/telegram/status`, `/api/telegram/link-token`, `/api/telegram/unlink`).
   - Exposes secret-token-protected webhook endpoint (`POST /api/telegram-webhook`).
   - Exposes DB-free keep-alive endpoint (`GET /health`).
4. **Frontend Layer (`family_expense_tracker.py` — Streamlit)**
   - Captures backend JWT on login (`_fetch_api_token`) and renders `render_telegram_panel()` in the main area.
5. **Isolated SplitEx Module (`splitex/` — Web + Telegram)**
   - Zero-collision namespace: all tables (`splitex_users`, `splitex_groups`, `splitex_members`, `splitex_expenses`, `splitex_expense_splits`, `splitex_password_resets`, `splitex_telegram_states`), session keys (`splitex_*`), and CSS classes (`splitex-*`) are isolated from Budget Tracker.
   - Web auth uses PBKDF2-HMAC-SHA256 (`splitex_users`), on-screen 15-minute reset tokens (`splitex_password_resets`), and reuses Budget Tracker's `superadmin` login (`base_db.authenticate_user('superadmin', ...)`) for the global SuperAdmin Dashboard.
   - Common **Read Only Link** (`/?splitex_invite=<token>&mode=readonly`) is available right under `Active Group: <Title>` for group-wide view-only sharing. Personalized member invite links (`/?splitex_invite=<token>&user=<email_prefix>`) are stored in `splitex_members.invite_link` (enabling one-click **Resend Link** and displaying the member's email beside their name) and open directly to **Sign In / New User**, requiring Creator approval via **Grant Add Access** (`access_level='add'`) or **Grant Full Access** (`access_level='full'`), and auto-expire (`is_settled = TRUE`) once all balances settle to ₹0.00.
   - Settlement engine (`splitex/engine.py`) computes per-member net balances (`paid - share`) and greedy minimum-transfer debt simplification (`simplify_debts`).
   - Telegram `/start` and `/menu` present `💰 Budget` and `🤝 SplitEx`; SplitEx lists incomplete trips (`len(transfers) > 0` or `0` expenses) and supports **Payment Entry** (`Date` → `Reason` → `Amount` → `Paid By` → `Equal Split` or `Custom Split` participant checkboxes) and **Settle Expenses**. Both Web and Telegram share the same two-step Equal vs. Custom Split selection.
   - Mobile App (`BudgetTrackerMobile/`) consumes `/api/expenses/subcategories/{user_id}` and `/api/splitex/*` (`splitex/api.py`) using isolated `splitexAuthToken` / `splitexUserData` storage, exposing `SplitExAuthScreen`, `SplitExHomeScreen`, and `SplitExGroupScreen` from the green **SplitEx** button on `LoginScreen`.

---

### 2.2 End-to-End Sequence Flows

#### A. Account Linking Flow
```mermaid
sequenceDiagram
    participant U as User (Browser)
    participant ST as Streamlit App
    participant API as FastAPI Backend
    participant DB as Neon PostgreSQL
    participant TG as Telegram App / API

    U->>ST: Clicks "Connect Telegram"
    ST->>API: POST /api/telegram/link-token (Bearer JWT)
    API->>DB: INSERT telegram_link_tokens (10-min TTL)
    API->>TG: GET /getMe (cached bot_username)
    API-->>ST: {"deep_link": "https://t.me/<bot>?start=<token>"}
    ST-->>U: Shows link button + /start <token> fallback
    U->>TG: Sends /start <token>
    TG->>API: POST /api/telegram-webhook
    API->>DB: Validate & delete token, set users.telegram_chat_id
    API->>TG: sendMessage ("Account linked!")
```

#### B. Expense Logging & Slot-Filling Flow
```mermaid
sequenceDiagram
    participant U as User (Telegram)
    participant API as FastAPI Webhook
    participant AI as Gemini 2.5 Flash
    participant DB as Neon PostgreSQL

    U->>API: "878 for eb bill"
    API->>DB: Lookup user by chat_id & check pending_expenses
    API->>AI: Extract {amount, comment, date, payment_mode, payment_details}
    API->>DB: Upsert pending_expenses (awaiting_field='category')
    API-->>U: Inline Keyboard: Categories (DB + defaults)
    U->>API: callback_query (cat_i:0)
    API->>DB: Update category, set awaiting_field='subcategory'
    API-->>U: Inline Keyboard: Subcategories
    U->>API: callback_query (sub_i:...) -> payment_mode -> payment_details -> date -> comment
    API->>DB: INSERT public.expenses (with computed year, month)
    API->>API: recalculate_allocation_for_category()
    API->>DB: DELETE pending_expenses row
    API-->>U: "✅ Expense Saved!" summary
```

---

### 2.3 Database Design & Idempotency
1. **`public.users.telegram_chat_id` (`BIGINT UNIQUE`)**
   - Nullable; enforces 1-to-1 mapping between a Telegram chat and a user account.
   - Linking a chat automatically clears any stale link to that `chat_id` before binding the new `user_id`.
2. **`public.telegram_link_tokens`**
   - `token TEXT PRIMARY KEY`, `user_id INTEGER REFERENCES users(id) ON DELETE CASCADE`, `expires_at TIMESTAMP NOT NULL`.
   - Single-use: deleted immediately upon consumption or expiration check.
3. **`public.pending_expenses`**
   - `chat_id BIGINT PRIMARY KEY` ensures at most one active draft per chat.
   - Stores partial slots (`amount`, `date`, `category`, `subcategory`, `payment_mode`, `payment_details`, `comment`) and `awaiting_field` so multi-turn conversations survive Render container restarts.
   - `last_update_id BIGINT` paired with an in-memory `deque(maxlen=1000)` prevents duplicate processing on Telegram webhook retries.

---

### 2.4 Slot-Filling State Machine
Fields are validated and prompted in deterministic order:
1. **`amount`**: Numeric `> 0`. Parsed by Gemini or regex; if missing, prompts text input.
2. **`category`**: Strictly fetched from `public.allocations` for the user's current (or target expense date's) `year` and `month` via `db.get_categories(user_id, year, month)`. If no allocations exist for that period, the bot prompts the user to create them in the Allocations tab first.
3. **`subcategory`**: Base 13-option list merged with any custom subcategories previously saved by the user (`db.get_user_distinct_subcategories(user_id)`). In Streamlit, users can select `➕ Add Custom Subcategory...` and type a new value; in Telegram, users can tap `✏️ Type Custom` (`sub:__other__`) and reply with text. Either way, it persists in `expenses.subcategory` and automatically appears in both apps thereafter.
4. **`payment_mode`**: Fixed 5-option inline keyboard (`UPI`, `Credit Card`, `Debit Card`, `Netbanking`, `Cash`).
5. **`payment_details`**: Distinct recent `expenses.payment_details` for `user_id` (up to 8) + `✏️ Type Other` free-text mode.
6. **`date`**: `[ Today ]` / `[ Yesterday ]` buttons or typed date (`DD-MM-YYYY`, `YYYY-MM-DD`, etc.), normalized to `YYYY-MM-DD` (`config.DATE_FORMAT`).
7. **`comment`**: Required if `subcategory == "Others"`; otherwise optional with a `⏭️ Skip` button.

*Navigation Controls:* Every prompt includes `[ ⬅️ Back ]` (`nav:back`, clearing the previous slot in `FIELD_ORDER` so the user can revise it) and `[ ❌ Cancel ]` (`nav:cancel`, deleting `pending_expenses`). Users can also type `back`, `/back`, `cancel`, `/cancel`, `reset`, or `/reset` at any step.

*Callback Data Constraint:* Telegram limits `callback_data` to 64 bytes UTF-8. Indexed tokens (`cat_i:<idx>`, `sub_i:<idx>`, `pmode_i:<idx>`, `bank_i:<idx>`) are used instead of raw strings to guarantee payloads never exceed 64 bytes.

---

### 2.5 Security & Concurrency Model
- **Webhook Authentication:** `X-Telegram-Bot-Api-Secret-Token` compared via `hmac.compare_digest` against `TELEGRAM_WEBHOOK_SECRET` (`403 Forbidden` on failure).
- **User Authorization:** Every non-command message/callback verifies `chat_id` exists in `public.users`. Unlinked users are directed to `https://family-budget-tracker.onrender.com`.
- **Thread Safety:** `MultiUserDB` holds a single `psycopg2` connection (`self.conn`); `api.py` serializes webhook updates with `threading.Lock()` (`_telegram_webhook_lock`) to prevent concurrent cursor corruption.
- **SQLAlchemy Driver Normalization:** `_normalize_pg_urls()` ensures `create_engine()` always uses `postgresql+psycopg2://` while `psycopg2.connect()` receives `postgresql://`.


---

### 2.6 Balance Sheet Data Flow (`get_balance_sheet_data` / `get_household_balance_sheet`)
- **Database (`multi_user_database.py`):**
  - `get_balance_sheet_data(user_id)` aggregates `SUM(allocated_amount)` from `allocations` grouped by `(year, month)` and `SUM(amount)` from `expenses` grouped by `(year, month)` (falling back to `date` `YYYY-MM` if `year`/`month` is null), computing `balance = allocated - spent` for each month across all active years (sorted descending by year, ascending by month).
  - `get_household_balance_sheet(household_id, requesting_user_id, is_admin)` returns all active household members (ordered with Self first) when `is_admin=True`, or only the requesting user when `is_admin=False`.
- **Backend API (`api.py`):**
  - `GET /api/balance-sheet/{user_id}` (JWT protected, enforces `current_user["user_id"] == user_id`) returns `{"status": "success", "data": {"is_admin": bool, "members": [...]}}`.

- **`spend_type` Column & Slot-Filling:** Added `spend_type TEXT` to `expenses` and `pending_expenses` (auto-migrated for SQLite & PostgreSQL). `telegram_service.py` `FIELD_ORDER` now prompts `spend_type` (`Necessary` | `Unnecessary` inline buttons `stype_i:0` / `stype_i:1`) immediately after `payment_details`.
- **PostgreSQL `RealDictCursor` Compatibility:** `get_balance_sheet_data()` reads columns by name (`year`, `month`, `total_alloc`, `date`, `amount`) with tuple fallback so PostgreSQL `RealDictRow` never raises `KeyError: 0`.
- **Startup Fast-Path & Resource Caching:** `MultiUserDB._initialize_tables()` runs a single `information_schema` existence check on PostgreSQL (`expenses.spend_type`, `pending_expenses.spend_type`, `monthly_settlements`, `telegram_link_tokens`) and returns immediately when already migrated. `family_expense_tracker.py` uses `st.cache_data.clear()` instead of `st.cache_resource.clear()` so `@st.cache_resource` (`get_database()`) stays warm across mutations and refreshes.
- **Balance Sheet Category & Yearly Cumulative Structure:** `get_balance_sheet_data(user_id)` parses expense dates (`YYYY-MM`, matching `get_all_allocations`) and returns `{ "<year>": { "yearly_cumulative": [{category, allocated, spent, balance}], "months": { "<month>": [{category, allocated, spent, balance}] } } }`.
- **Telegram Remaining Category Balance:** `MultiUserDB.get_category_allocation_balance(user_id, category, year, month)` computes `allocated_amount - SUM(expenses.amount)` for the target period, and `telegram_service._prompt_next_missing_field()` appends it to the saved expense confirmation summary.
- **Payment Details Options Endpoint:** `GET /api/expenses/payment-details/{user_id}` (JWT protected) merges `MultiUserDB.get_user_distinct_payment_details(user_id, limit=50)` case-insensitively for web & mobile dropdowns.
- **SplitEx Revamp Architecture:**
  - `splitex_users.upi_id`, `splitex_groups.is_frozen`, `splitex_groups.owner_is_member`, `splitex_members.upi_id`, `splitex_members.member_role` (`owner`|`co_owner`|`admin`|`member`), and `splitex_settlement_requests` (`owed_amount`, `paid_amount`, `payment_method`, `status`, `settlement_type`).
  - `SplitExDB.get_user_permissions(group_id, user_id, is_superadmin)` computes role flags and enforces `is_frozen` across add/edit/delete expense endpoints.
  - `SplitExDB.initiate_settlement_request(...)` + `verify_and_settle_request(..., settlement_type='full'|'partial')` handle receiver-verified partial and full settlements.
- **Explicit Group Deletion Order:** `SplitExDB.delete_group()` deletes child records in dependency order (`splitex_settlement_requests` -> `splitex_expense_splits` -> `splitex_expenses` -> `splitex_members` -> `splitex_groups`) to satisfy `splitex_expense_splits_member_id_fkey` and `paid_by_member_id` constraints cleanly on PostgreSQL.
- **Pre-Invite Role & Access Persistence:** `SplitExDB.add_member(..., member_role=...)` sets initial `member_role` and `access_level` (`'full'` for `admin`/`co_owner`, `'none'` for `member`), and `splitex/ui.py` + `SplitExGroupScreen.js` expose role/access controls for all non-owner members regardless of `linked_user_id`.
- **SplitEx Telegram Permissions & Settlements:** `splitex/telegram.py` calls `SplitExDB.get_accessible_groups()`, `get_user_permissions()`, `initiate_settlement_request()`, and `verify_and_settle_request()`.
- **Legacy `splitex_settlement_requests` Migration:** `SplitExDB._init_tables()` adds `owed_amount`, `paid_amount`, and `settlement_type` columns if missing and drops `NOT NULL` on any legacy `amount` column.
- **Unified SplitEx + Budget Tracker Login Fallback:** `POST /api/splitex/auth/login` trims email input and, if `splitex_users` authentication fails (e.g., when a user's SplitEx record was auto-provisioned via Telegram with a random password), falls back to verifying against `MultiUserDB.authenticate_user()` and auto-links their `splitex_users` record.
- **SplitEx Invite Link Fast-Loading:** Cached `_get_splitex_db()` with `@st.cache_resource(show_spinner=False)`, added a single-query PostgreSQL schema fast-path in `SplitExDB._init_tables()`, refreshed `splitex_invite` query params on new link opens, and wrapped `render_splitex_app()` in error handling so WhatsApp/mobile browser links load fast without blank-screen hangs.
- **Offline Settlement & Reject State Machine:** `SplitExDB.initiate_settlement_request()` accepts `offline_upi` / `offline_cash`, rejects `online` and duplicate pending requests for `(group_id, from_member_id, to_member_id)`. `SplitExDB.verify_and_settle_request()` enforces `0 < partial_amount < owed_amount`, and `SplitExDB.reject_settlement_request()` sets `status = 'rejected'`. `GET /api/splitex/groups/{group_id}` strips `upi_id` from `members` and only attaches `to_upi_id` for the debtor of each transfer.
- **Group Deletion User Cleanup:** When a group is deleted via `SplitExDB.delete_group()`, all child records (`splitex_settlement_requests`, `splitex_expense_splits`, `splitex_expenses`, `splitex_members`, `splitex_groups`) and non-owner `splitex_users` / `splitex_password_resets` login records (not belonging to any other remaining group) are deleted, leaving only the Group Owner's login details in `splitex_users`.

- **React Web Frontend (`web-react/`) & Chatbot Endpoint (`api.py`):**
  - `web-react/src/api/client.js` provides two JWT-authenticated `axios` instances (`api` using `bt_token` and `splitexApi` using `sx_token`) targeting `VITE_API_BASE_URL` (default `https://family-budget-api-seyi.onrender.com`).
  - Added `POST /api/chatbot` to `api.py` (JWT protected, lazy-initializing `ChatbotEngine` and calling `process_query(...)`) and optional `StaticFiles` mount at `/app` when `web-react/dist` is present.
  - `BudgetTrackerMobile/android/app/build.gradle` uses `applicationId 'com.padmapriyae.BudgetTrackerMobile.react'` and a release `applicationVariants` hook to emit `BudgetTracker_react.apk` without colliding with the original `com.padmapriyae.BudgetTrackerMobile` package.
- **Chatbot Resilience & API DB Fix (`chatbot_engine.py`, `api.py`):**
  - Fixed `POST /api/chatbot` in `api.py` to pass `db_connection=db` (`MultiUserDB` instance) instead of `db.conn`.
  - Added `LLMClient.FALLBACK_MODELS` (`gemini-2.5-flash` -> `gemini-2.5-flash-lite` -> `gemini-2.0-flash` -> `gemini-2.0-flash-lite`) automatic fallback on `503 UNAVAILABLE` / `429 RESOURCE_EXHAUSTED`, plus deterministic SQL & formatting fallback (`_build_fallback_sql`, `_format_results_fallback`) in `ChatbotEngine._handle_data_query()` when all Gemini models are overloaded.
- **Thread-Local DB Connections & Connection Pooling (`multi_user_database.py`, `api.py`):** `MultiUserDB.conn` is a `threading.local()` property backed by `_create_connection()` (with TCP keepalives), and `self.engine` uses SQLAlchemy `QueuePool` (`pool_size=5`, `max_overflow=10`, `pool_pre_ping=True`, `pool_recycle=240`, `connect_timeout=10`) instead of `NullPool` so Neon idle SSL drops never return silent empty payloads. `_read_df(..., raise_on_error=True)` retries once after `engine.dispose()` and raises on persistent failures so `api.py` returns HTTP `503` instead of a false `200 OK []`. `authenticate_user()` uses `LOWER(email)` and retries once on dropped connections.
- **Bank Master & Bank Balance Calculation (`multi_user_database.py`):**
  - `banks` table (unique index on `LOWER(name)`) + `bank_balance_adjustments` table (`user_id`, `year`, `bank_id`, `adjustment_type` `DEBT`/`ADHOC_ADD`/`ADHOC_SUB`, `amount`, `reason`, `created_at`), auto-migrated in `_init_bank_schema_and_seed()`.
  - `get_bank_balance_summary(user_id, year)` computes prior-year carry-forward (`Bal Car Prev Yr`), `Cumulative Curr Yr Bal Value = Bal Car Prev Yr + SUM(allocations.allocated_amount - allocations.spent_amount)` across all months of the year (excluding Income bank accounts), and `Curr Yr Bal = (Cumulative Curr Yr Bal Value + Add Adhoc Amt) - (Cumulative Debt + Adhoc Amt Sub)` across all active allocation/adjustment banks.
- **Global Subcategories & User-Specific Payment Details (`multi_user_database.py`, `api.py`):**
  - `subcategories` table (`id`, `name`, `created_by_user_id`, `created_at`, unique on `LOWER(name)`) pre-seeded with 16 standard subcategories; `ensure_global_subcategory()` persists custom entries from `add_expense`, `update_expense`, and `add_telegram_expense` globally, and `get_user_distinct_subcategories()` returns strictly `subcategories` (excluding legacy `expenses.subcategory` history).
  - `user_payment_details` table (`id`, `user_id`, `detail_name`, `created_at`, unique on `(user_id, LOWER(detail_name))`) pre-seeded by user email (`bossvino@gmail.com`, `padmapriyaaruna@gmail.com`); `ensure_user_payment_detail()` persists custom entries per `user_id`, and `get_user_distinct_payment_details(user_id, limit)` unions strictly the user's `allocations.bank_name` and `user_payment_details` scoped to `user_id` (excluding legacy `expenses.payment_details` history).
- **Streamlit Web Portal Parity (`family_expense_tracker.py`):**
  - `_inject_futuristic_theme()` injects adaptive Dark/Light glassmorphism CSS (`ui_theme` toggle) and `main()` enforces a 5-minute inactivity timeout (`last_activity_ts`) plus cross-module session isolation with SplitEx.
  - `show_member_expense_tracking()` syncs `st.query_params["tab"]`, embeds `_render_bank_selector()` / `_resolve_bank_selection()` in Income & Allocations, uses `@st.dialog` for Allocation Edit/Delete, Expense Delete confirmation, and Bank Balance Adjustment Reason modals, and renders the Plotly Review Analytics Board and `🏦 Bank Balance` tab.
