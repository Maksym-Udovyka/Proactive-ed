-- progress: особисті завдання (без навчального плану).
-- plan_id IS NULL означає особисте завдання; його бачить і змінює лише автор.
-- Повторний запуск безпечний.
BEGIN;

ALTER TABLE progress.tasks ALTER COLUMN plan_id DROP NOT NULL;

-- Заняття завжди належить плану, тому особисте завдання не може на нього посилатися
ALTER TABLE progress.tasks DROP CONSTRAINT IF EXISTS tasks_session_requires_plan;
ALTER TABLE progress.tasks ADD CONSTRAINT tasks_session_requires_plan
    CHECK (study_session_id IS NULL OR plan_id IS NOT NULL);

COMMIT;
