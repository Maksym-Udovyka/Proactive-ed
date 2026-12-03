-- progress: фактично витрачений час у хвилинах.
-- Для відміток доступний лише для занять; NULL у старих відмітках означає
-- "дорівнює плановому". Повторний запуск безпечний.
BEGIN;

ALTER TABLE progress.tasks ADD COLUMN IF NOT EXISTS actual_minutes INT;
ALTER TABLE progress.tasks DROP CONSTRAINT IF EXISTS tasks_actual_minutes_range;
ALTER TABLE progress.tasks ADD CONSTRAINT tasks_actual_minutes_range
    CHECK (actual_minutes BETWEEN 1 AND 1440);

ALTER TABLE progress.completions ADD COLUMN IF NOT EXISTS actual_minutes INT;
ALTER TABLE progress.completions DROP CONSTRAINT IF EXISTS completions_actual_minutes;
ALTER TABLE progress.completions ADD CONSTRAINT completions_actual_minutes
    CHECK (actual_minutes IS NULL
           OR (item_type = 'session' AND actual_minutes BETWEEN 1 AND 1440));

COMMIT;
