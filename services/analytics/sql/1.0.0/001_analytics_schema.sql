-- Схема analytics: посилання, якими власник ділиться своєю статистикою.
-- Потребує схему auth (таблиця auth.users).
-- Зовнішнього ключа на planning навмисно немає: зв'язок перевіряє сервіс.

BEGIN;

CREATE SCHEMA analytics;

CREATE TYPE analytics.share_period AS ENUM ('week', 'month', 'all');

CREATE TABLE analytics.shares (
    share_id         INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id         INT NOT NULL REFERENCES auth.users(user_id) ON DELETE CASCADE,
    token            TEXT NOT NULL UNIQUE,
    plan_id          INT,                   -- NULL означає всю статистику
    period           analytics.share_period NOT NULL DEFAULT 'week',
    include_personal BOOLEAN NOT NULL DEFAULT false,
    expires_at       TIMESTAMPTZ NOT NULL,
    revoked_at       TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- особисті завдання не належать жодному плану
    CONSTRAINT shares_personal_without_plan CHECK (plan_id IS NULL OR NOT include_personal)
);
CREATE INDEX idx_shares_owner ON analytics.shares(owner_id);

COMMIT;
