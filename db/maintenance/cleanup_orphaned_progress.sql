-- Разове прибирання даних progress, що лишилися від планів і занять, видалених
-- до підключення RabbitMQ. Повторний запуск нічого не змінює.
-- Відмітки про виконання та історія статусів не змінюються.
-- Потребує схем planning (з таблицею outbox) і progress.

\set ON_ERROR_STOP on

BEGIN;

\echo 'Задачі видалених планів (позначаються видаленими):'
UPDATE progress.tasks t SET deleted_at = now()
WHERE t.plan_id IS NOT NULL
  AND t.deleted_at IS NULL
  AND NOT EXISTS (SELECT 1 FROM planning.plans p WHERE p.plan_id = t.plan_id);

\echo 'Цілі видалених планів (позначаються видаленими):'
UPDATE progress.goals g SET deleted_at = now()
WHERE g.deleted_at IS NULL
  AND NOT EXISTS (SELECT 1 FROM planning.plans p WHERE p.plan_id = g.plan_id);

\echo 'Задачі з видаленим заняттям (звʼязок прибирається):'
UPDATE progress.tasks t SET study_session_id = NULL
WHERE t.study_session_id IS NOT NULL
  AND t.deleted_at IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM planning.study_sessions s
      WHERE s.study_session_id = t.study_session_id AND s.plan_id = t.plan_id
  );

COMMIT;

\echo 'Невідправлені події в planning.outbox (очікується 0):'
SELECT count(*) AS unpublished FROM planning.outbox WHERE published_at IS NULL;
