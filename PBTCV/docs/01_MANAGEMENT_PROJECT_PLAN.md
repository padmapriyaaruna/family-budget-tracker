# Family Budget Tracker — Telegram Bot Integration
## 1. High-Level Management Project Plan

### 1.1 Executive Summary
This project adds a **Telegram Expense-Tracking Bot** (`@bdgttrac_bot`) to the existing **Family Budget Tracker** platform (Streamlit web application + FastAPI backend + Neon PostgreSQL database). Users link their Telegram account once from the web app and can then log daily expenses conversationally from mobile or desktop (e.g., `"878 for eb bill"`), with AI-assisted extraction and guided button prompts ensuring 100% column-level data completeness.

---

### 1.2 Business Objectives
- **Frictionless Expense Capture:** Reduce expense entry time from ~45 seconds (open browser → login → navigate → fill form) to ~10 seconds via Telegram chat.
- **Data Completeness & Accuracy:** Enforce all required budget columns (`amount`, `category` from the current month's allocations, `subcategory` with custom entry support, `payment_mode`, `payment_details`, `date`, `comment`) through interactive Telegram inline keyboards and web dropdowns.
- **Zero Additional Infrastructure Cost:** Run within existing Render free-tier services (`family-budget-api-seyi`, `family-budget-tracker`), Neon PostgreSQL, and Gemini 2.5 Flash free tier.
- **Multi-User Isolation:** Maintain strict per-user data isolation and household budget allocation synchronization.

---

### 1.3 Scope
#### In Scope
- One-click account linking/unlinking from the Streamlit web app (`Connect Telegram` / `Unlink Telegram`), plus manual `/start <token>` fallback for networks blocking `t.me`.
- Secure Telegram webhook ingestion with secret-token verification and retry deduplication.
- Natural-language expense parsing using Google Gemini (`gemini-2.5-flash`) with regex fallback.
- Interactive slot-filling workflow for missing fields (`amount`, `category`, `subcategory`, `payment_mode`, `payment_details`, `date`, `comment`).
- Conversational budget insights in Telegram via `/ask <question>` or natural-language questions (powered by `ChatbotEngine`).
- **Isolated SplitEx Module (`splitex/`):** Splitwise-style group expense splitting accessible from the landing page (`SplitEx` button) and Telegram (`/start` / `/menu` mode switcher: **Budget** vs. **SplitEx**), supporting separate `splitex_users` auth (plus SuperAdmin reuse), trip groups, participants, WhatsApp (`wa.me`) member invite links with Read-Only / Sign-In modes, Creator Grant-Access approval, on-screen Forgot Password token reset, automatic link expiry on settlement, equal/custom splits, debt simplification, and one-click settlements.
- **Mobile App Parity (`BudgetTrackerMobile/`):** Incorporated custom subcategory entry (`AddExpenseScreen`, `EditExpenseModal`) and the full isolated **SplitEx** module (`SplitExAuthScreen`, `SplitExHomeScreen`, `SplitExGroupScreen`) backed by `/api/splitex/*` REST endpoints (excluding Telegram bot features).
- Automatic budget allocation recalculation upon expense creation.
- Keep-alive health endpoint (`GET /health`) for Render free-tier uptime monitoring.

#### Out of Scope (Future Phases)
- Receipt OCR / image-based expense extraction.
- Editing or deleting previously saved expenses directly from Telegram.
- Income or budget allocation management via Telegram.

---

### 1.4 High-Level Architecture
```
[User in Telegram] <---> [Telegram Bot API] <---> [FastAPI Backend (Render)]
                                                        |       |
                                         [Gemini 2.5 Flash]   [Neon PostgreSQL]
                                                                |
[User in Browser]  <---> [Streamlit Web App (Render)] ----------+
```

---

### 1.5 Delivery Phases & Milestones
| Phase | Deliverable | Status |
|---|---|---|
| **Phase 1: Database Foundation** | Schema updates (`users.telegram_chat_id`, `telegram_link_tokens`, `pending_expenses`) + idempotent auto-migration | Completed |
| **Phase 2: Backend API & Bot Engine** | `/health`, `/api/telegram/*` endpoints, webhook security, Gemini parser, full-column slot-filling engine | Completed |
| **Phase 3: Web Frontend Integration** | Streamlit `🤖 Telegram Bot` panel with JWT auth, deep-link generation, `/start` fallback, status & unlink | Completed |
| **Phase 4: Deployment & Verification** | Dependency resolution, Render auto-deploy, Telegram `setWebhook`, end-to-end live testing | Completed |

---

### 1.6 Key Risks & Mitigations
| Risk | Impact | Mitigation |
|---|---|---|
| **Render Free-Tier Cold Starts** | Webhook retries or login timeouts (~30–50s wake-up) | `update_id` deduplication prevents duplicate expenses; `25s` API timeouts in Streamlit; `GET /health` supports external keep-alive pings |
| **ISP Blocking of `t.me` Links** | Users unable to open deep-link URL in browser | Web UI displays copyable `@bdgttrac_bot` + `/start <token>` manual command fallback |
| **AI Parsing Failures / Rate Limits** | Bot fails to parse free-text expense | Regex fallback extracts numeric amount & comment; missing fields are collected via buttons |
| **Unauthorized Webhook Calls** | Spoofed expense insertions | `X-Telegram-Bot-Api-Secret-Token` verified with `hmac.compare_digest` (`403` on mismatch) |

---

### 1.7 Success Criteria
- Users can link and unlink Telegram from `https://family-budget-tracker.onrender.com` without manual DB edits.
- Expenses logged in Telegram appear immediately in the web app with all 7 user-facing columns populated and allocations updated.
- Duplicate Telegram webhook retries never create duplicate database rows.


---

### 1.8 Balance Sheet Remodel (Savings Tab Update)
- **Web App (`family_expense_tracker.py`):** Replaced the `💰 Savings` tab with `📊 Balance Sheet`.
  - **Family Admin View:** Displays an expandable dropdown per household member (including Self); inside each member, a year-wise dropdown (`Select Year`) displays a month-wise table with **Month | Allocations | Spent | Balance** and a yearly **Total** row.
  - **Member View:** Displays the year-wise dropdown directly for the logged-in member's own **Allocations | Spent | Balance** breakdown.
- **Mobile App (`BudgetTrackerMobile/`):** Updated Dashboard action label to `View Balance Sheet` and remodeled `SavingsScreen.js` to match the member-wise (for Admin) -> year-wise -> month-wise **Allocations | Spent | Balance** layout.

- **Balance Sheet Tab Label & Fix:** Renamed tab to `₹ Balance Sheet` (with Rupee symbol) across Web & Mobile, and fixed `get_balance_sheet_data` to support `RealDictCursor` (PostgreSQL) dictionary rows.
- **Spend Type Classification:** Added `Spend Type` (`Necessary` | `Unnecessary`) dropdown below `Payment Details` in Streamlit Add/Edit Expense forms, Mobile `AddExpenseScreen.js` / `ExpensesListScreen.js`, Backend API (`ExpenseRequest`), and Telegram Bot slot-filling (`telegram_service.py`).
- **Startup & Cache Optimization:** Removed `st.cache_resource.clear()` eviction calls in `family_expense_tracker.py` (using `st.cache_data.clear()` instead) and added a single-query PostgreSQL schema fast-path in `MultiUserDB._initialize_tables()` so page refreshes do not repeatedly block on `Running get_database().`.
- **Balance Sheet Category Breakdown & Yearly Cumulative Balance:** Updated `₹ Balance Sheet` in both Streamlit and Mobile (`SavingsScreen.js`) to display category-level `Category | Allocated Amount | Spent Amount | Balance` per selected month (matching the Allocations tab) plus an adjacent **Yearly Cumulative Balance** dropdown showing per-category yearly totals.
- **Telegram Remaining Category Balance:** After saving an expense via the Telegram bot (`telegram_service.py`), the confirmation message now displays `Remaining Balance (<Category>)` for that month.
- **Custom Payment Details Dropdown:** Updated `Payment Details` in Streamlit Add/Edit Expense forms and Mobile `AddExpenseScreen.js` to show a dropdown of previously saved payment details plus `➕ Add Custom Payment Details...` (so newly typed values persist and appear in the dropdown on subsequent entries).
- **SplitEx Revamp (Roles, Expense Freeze, UPI & Partial/Full Settlement):**
  - **Owner Group Creation:** Owner chooses **Also Join as Member** (requires `upi_id`) or **Manage Group Only**.
  - **Role Hierarchy:** **Owner** (full control + delete group), **Co-Owner** (all Owner powers except delete group), **Admin** (member management, access grants, add/edit/delete expenses; cannot freeze or delete group), **Member** (`View Only`, `Add Only`, `Add & Edit`, `Full`).
  - **Expense Freeze:** Owner / Co-Owner can freeze/unfreeze expenses; while frozen, no other member or Admin can add/edit/delete expenses.
  - **UPI & Partial/Full Settle Up:** Mandatory `upi_id` on invite registration (optional when owner adds member). Payers enter full or partial amount and choose **Offline / Cash** or **Online (UPI App / QR)**; receivers verify receipt as **Fully Settled** or **Partially Settled**, reducing or clearing the owed balance.
- **Role Selection on Add Member & Unlinked Role/Access Controls:** Added `member_role` (`Member Only`, `Admin`, `Co-Host`) selector directly to the Add Person form, and made the Role Switcher (Owner & Co-Host only) and Access Level controls visible against every member row even before they join via invite link.
- **SplitEx Telegram Sync:** Updated `splitex/telegram.py` to list all accessible/shared groups, enforce `can_add_expense` and `is_frozen` checks on Telegram expense entry, and support role-based Offline Settle Up (`splitex_payoff`) plus receiver Full/Partial verification (`splitex_vfull` / `splitex_vpart`).
- **SplitEx Offline Settle Up (UPI / Cash) & 3-Action Creditor Verification:**
  - Disabled Online Payment (`Coming Soon`); each creditor debt row has an independent **Settle Up** button opening **Offline → UPI** (showing only that creditor's `upi_id` with a Copy button, or `"UPI ID not provided by this user"`) or **Offline → Cash**.
  - Removed `upi_id` from all other views (member lists, summaries, cards).
  - Creditors see **Verify** (full settlement), **Partially Settled** (inline/modal partial amount input `> 0` and `< owed_amount`, reducing owed balance and re-enabling Settle Up), and **Reject** (cancels claim without altering balance and re-enables Settle Up).

- **React (Vite) + Tailwind CSS Web App (`web-react/`) & Side-by-Side Android Build:**
  - Added a standalone React + Tailwind CSS frontend in `web-react/` connecting to `https://family-budget-api-seyi.onrender.com` for both Family Budget Tracker (all 5 tabs, SuperAdmin, Household Members, AI Chatbot, Telegram linking) and SplitEx (read-only links, invite onboarding with mandatory `upi_id`, roles/access, freeze/unfreeze, expenses, offline UPI/Cash Settle Up with Verify/Partially Settled/Reject).
  - Kept all Streamlit files (`family_expense_tracker.py`, `streamlit_app.py`, `splitex/ui.py`), PostgreSQL schema, and Telegram services untouched.
  - Configured `BudgetTrackerMobile/android/app/build.gradle` (`applicationId 'com.padmapriyae.BudgetTrackerMobile.react'`) and `strings.xml` (`Family Budget Tracker (React)`) to output `BudgetTracker_react.apk` for side-by-side Android installation.
- **FamiFi Mobile UI Modernization (`BudgetTrackerMobile/`):**
  - Renamed the side-by-side Android app (`com.padmapriyae.BudgetTrackerMobile.react`, `BudgetTracker_react.apk`) to **FamiFi** (`strings.xml`, `app.json`, `LoginScreen.js`).
  - Added `src/theme.js` (emerald/teal/slate palette with high-contrast inputs/placeholders) and `src/screens/ReviewAnalyticsScreen.js` (KPI health cards, tap-to-filter category spending bars, Allocated vs. Spent comparison, Spend Type discipline, Payment Modes, and Top Subcategories).
  - Updated `DashboardScreen.js` (`Analytics & Review` navigation) and `ViewFamilyMembersScreen.js` (**Reset Password** + Invite Token visibility).
- **Master Bank List & Bank Balance Tab (`multi_user_database.py`, `api.py`, `web-react/`):**
  - Added pre-seeded `banks` master table (28 major Indian banks + custom bank creation deduplicated case-insensitively) and `bank_id`/`bank_name` columns on `income` and `allocations`.
  - Added searchable/creatable **Deposit Bank** dropdown in Add Income and **Bank** dropdown in Add Allocation (`BankSelect.jsx`).
  - Added **Bank Balance** tab (`#/bank-balance`, `BankBalanceTab.jsx`) immediately after `₹ Balance Sheet` with Year filter, 6-column summary table (`Bank`, `Bal Car Prev Yr`, `Curr Yr Bal`, `Debt`, `Add Adhoc Amt`, `Adhoc Amt Sub`), mandatory **Reason** popup modal on Debt/Ad-hoc edits, and a right-side **Adjustment Reasons** audit log panel.
- **Mobile & Telegram Bank Tracking Sync (`BudgetTrackerMobile/`, `telegram_service.py`):**
  - Replicated searchable/creatable `BankPickerModal` into `AddIncomeScreen.js` (Deposit Bank) and `AddAllocationScreen.js` (Bank), and added `BankBalanceScreen.js` (Year selector, `Bal Car Prev Yr`, `Curr Yr Bal`, editable `Debt`/`Add Adhoc Amt`/`Adhoc Amt Sub` with Reason popup modal, and Adjustment Reasons log) wired to `DashboardScreen.js` & `App.js`.
  - Updated `telegram_service.py` expense entry (`_get_payment_detail_options`) to merge saved payment details with the master `banks` list during expense slot-filling.
- **Global Subcategories & User-Specific Payment Details (`multi_user_database.py`, `api.py`, `web-react/`, `BudgetTrackerMobile/`):**
  - Pre-seeded 16 common subcategories (`Investment`, `School Fee`, `Rent`, `Maintenance`, `Grocery - Online`, `Grocery - Offline`, `Food - Online`, `Food - Offline`, `Shopping - Online`, `Shopping - Offline`, `Mobile`, `OTT`, `Electricity`, `Internet`, `Others`, `Miscalaneous`) globally across all users; any custom subcategory added by a user is persisted globally and visible to all users.
  - Made `Payment Details` strictly user-specific: merges the user's own Allocation banks, user-specific pre-seeded cards (`bossvino@gmail.com`, `padmapriyaaruna@gmail.com`), and any custom payment details added by that user (isolated per user).
- **Streamlit Portal Parity (`family_expense_tracker.py`):**
  - Replicated React Web UI features and styling into Streamlit: adaptive Light/Dark 3D glassmorphism theme with `👛` branding, URL `?tab=` sync, 5-minute inactivity auto-logout, cross-module Budget/SplitEx session isolation, Deposit Bank / Bank selectors in Income & Allocations, `@st.dialog` Allocation Edit & Delete confirmations, Expenses `Payment Details` / `Spend Type` filters & Delete confirmation, interactive Plotly Review Analytics Board, and the `🏦 Bank Balance` tab with Reason modal and Adjustment Reasons log.
