-- Схема progress: відмітки про виконання, завдання, історія статусів і цілі.
-- Потребує схему auth (таблиця auth.users).
-- Зовнішніх ключів на схему planning навмисно немає: історія має зберігатися
-- навіть після видалення плану, сесії або події.

BEGIN;

CREATE SCHEMA progress;

CREATE TYPE progress.item_type   AS ENUM ('session', 'event');
CREATE TYPE progress.task_status AS ENUM ('not_started', 'in_progress', 'done', 'postponed');
CREATE TYPE progress.goal_metric AS ENUM ('study_hours', 'completed_sessions', 'completed_tasks', 'completion_percent');

CREATE FUNCTION progress.set_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Відмітки "виконано" для сесій і подій (зі знімком даних на момент відмітки)
CREATE TABLE progress.completions (
    completion_id   INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plan_id         INT NOT NULL,
    item_type       progress.item_type NOT NULL,
    item_id         INT NOT NULL,
    title           VARCHAR(200) NOT NULL,
    item_kind       VARCHAR(20) NOT NULL,   -- activity_type або event_type
    planned_minutes INT CHECK (planned_minutes > 0 AND planned_minutes <= 1440),
    scheduled_at    TIMESTAMPTZ,            -- лише для сесій
    scheduled_date  DATE,                   -- лише для подій
    completed_by    INT REFERENCES auth.users(user_id) ON DELETE SET NULL,
    completed_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    revoked_at      TIMESTAMPTZ,            -- заповнено, якщо відмітку знято
    CONSTRAINT completions_item_fields CHECK (
        (item_type = 'session'
            AND planned_minutes IS NOT NULL
            AND scheduled_at IS NOT NULL
            AND scheduled_date IS NULL)
        OR
        (item_type = 'event'
            AND planned_minutes IS NULL
            AND scheduled_at IS NULL
            AND scheduled_date IS NOT NULL)
    )
);
-- Активна відмітка для елемента може бути лише одна
CREATE UNIQUE INDEX uq_completions_active_item
    ON progress.completions(item_type, item_id) WHERE revoked_at IS NULL;
CREATE INDEX idx_completions_plan ON progress.completions(plan_id, completed_at);
CREATE INDEX idx_completions_completed_by ON progress.completions(completed_by);

-- Навчальні завдання (м'яке видалення через deleted_at)
CREATE TABLE progress.tasks (
    task_id          INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plan_id          INT NOT NULL,
    study_session_id INT,
    title            VARCHAR(200) NOT NULL,
    description      TEXT,
    status           progress.task_status NOT NULL DEFAULT 'not_started',
    due_date         DATE,
    created_by       INT REFERENCES auth.users(user_id) ON DELETE SET NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at       TIMESTAMPTZ
);
CREATE INDEX idx_tasks_plan ON progress.tasks(plan_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_tasks_created_by ON progress.tasks(created_by);

-- Історія зміни статусів (old_status порожній під час створення завдання)
CREATE TABLE progress.task_status_history (
    history_id INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id    INT NOT NULL REFERENCES progress.tasks(task_id) ON DELETE CASCADE,
    old_status progress.task_status,
    new_status progress.task_status NOT NULL,
    changed_by INT REFERENCES auth.users(user_id) ON DELETE SET NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_task_status_history_task ON progress.task_status_history(task_id, changed_at);
CREATE INDEX idx_task_status_history_changed_by ON progress.task_status_history(changed_by);

-- Навчальні цілі (поточне значення не зберігається, а обчислюється)
CREATE TABLE progress.goals (
    goal_id      INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plan_id      INT NOT NULL,
    title        VARCHAR(200) NOT NULL,
    metric       progress.goal_metric NOT NULL,
    target_value NUMERIC(10, 2) NOT NULL CHECK (target_value > 0),
    deadline     DATE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at   TIMESTAMPTZ,
    CONSTRAINT goals_percent_limit CHECK (metric <> 'completion_percent' OR target_value <= 100)
);
CREATE INDEX idx_goals_plan ON progress.goals(plan_id) WHERE deleted_at IS NULL;

-- Тригери updated_at
CREATE TRIGGER trg_tasks_updated_at BEFORE UPDATE ON progress.tasks
    FOR EACH ROW EXECUTE FUNCTION progress.set_updated_at();
CREATE TRIGGER trg_goals_updated_at BEFORE UPDATE ON progress.goals
    FOR EACH ROW EXECUTE FUNCTION progress.set_updated_at();

COMMIT;
