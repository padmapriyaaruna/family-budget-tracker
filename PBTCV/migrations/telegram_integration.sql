-- Idempotent Neon PostgreSQL Migration for Telegram Expense-Tracking Bot Integration

-- 1. Add telegram_chat_id to public.users
ALTER TABLE public.users
    ADD COLUMN IF NOT EXISTS telegram_chat_id BIGINT UNIQUE;

-- 2. Create public.telegram_link_tokens
CREATE TABLE IF NOT EXISTS public.telegram_link_tokens (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    expires_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 3. Create public.pending_expenses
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
