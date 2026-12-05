-- Кількість рядків у таблицях: порівняння баз після перенесення даних
SELECT 'auth.users' AS name, count(*) AS total FROM auth.users
UNION ALL
SELECT 'planning.plans' AS name, count(*) AS total FROM planning.plans
UNION ALL
SELECT 'planning.study_sessions' AS name, count(*) AS total FROM planning.study_sessions
UNION ALL
SELECT 'planning.events' AS name, count(*) AS total FROM planning.events
UNION ALL
SELECT 'planning.plan_members' AS name, count(*) AS total FROM planning.plan_members
UNION ALL
SELECT 'planning.plan_invites' AS name, count(*) AS total FROM planning.plan_invites
UNION ALL
SELECT 'planning.outbox' AS name, count(*) AS total FROM planning.outbox
UNION ALL
SELECT 'progress.completions' AS name, count(*) AS total FROM progress.completions
UNION ALL
SELECT 'progress.tasks' AS name, count(*) AS total FROM progress.tasks
UNION ALL
SELECT 'progress.task_status_history' AS name, count(*) AS total FROM progress.task_status_history
UNION ALL
SELECT 'progress.goals' AS name, count(*) AS total FROM progress.goals
UNION ALL
SELECT 'analytics.shares' AS name, count(*) AS total FROM analytics.shares
UNION ALL
SELECT 'unpublished', count(*) FROM planning.outbox WHERE published_at IS NULL
ORDER BY name;
