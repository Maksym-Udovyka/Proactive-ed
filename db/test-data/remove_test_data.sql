-- Удаляет тестовые данные, добавленные seed_test_data.sql.
-- Запуск: psql -v ON_ERROR_STOP=1 -v user_id=1 -f remove_test_data.sql
-- Вместе с тестовыми планами удаляется всё, что вы добавили внутрь них,
-- и ссылки на статистику этих планов. Ваши собственные планы не затрагиваются.

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

CREATE TEMP TABLE test_plans ON COMMIT DROP AS
    SELECT plan_id FROM planning.plans
    WHERE owner_id = :'user_id'::INT
      AND extract(microseconds FROM created_at)::BIGINT % 1000000 = 424242;

DELETE FROM progress.completions WHERE plan_id IN (SELECT plan_id FROM test_plans);
DELETE FROM progress.goals       WHERE plan_id IN (SELECT plan_id FROM test_plans);
-- история статусов удаляется вместе с заданиями (ON DELETE CASCADE)
DELETE FROM progress.tasks
WHERE plan_id IN (SELECT plan_id FROM test_plans)
   OR (plan_id IS NULL
       AND created_by = :'user_id'::INT
       AND extract(microseconds FROM created_at)::BIGINT % 1000000 = 424242);
DELETE FROM analytics.shares     WHERE plan_id IN (SELECT plan_id FROM test_plans);
-- занятия, события, участники и приглашения удаляются каскадом
DELETE FROM planning.plans       WHERE plan_id IN (SELECT plan_id FROM test_plans);

COMMIT;
