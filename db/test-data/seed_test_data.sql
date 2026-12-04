-- Тестовые планы, занятия, задания и цели для проверки аналитики.
-- Запуск: psql -v ON_ERROR_STOP=1 -v user_id=1 -f seed_test_data.sql
-- Даты считаются от сегодняшнего дня в часовом поясе пользователя.
-- Тестовые строки отличаются долями секунды в created_at (.424242):
-- по ним remove_test_data.sql удаляет только добавленное этим скриптом.

\set ON_ERROR_STOP on
SET client_encoding = 'UTF8';

BEGIN;

SELECT set_config('seed.user_id', :'user_id', true) \g /dev/null

DO $seed$
DECLARE
    uid    INT := current_setting('seed.user_id')::INT;
    tz     TEXT;
    today  DATE;
    monday DATE;
    mark   TIMESTAMPTZ := date_trunc('second', now() - INTERVAL '60 days')
                          + INTERVAL '0.424242 seconds';
    math   INT;
    eng    INT;
    py     INT;
    slot   RECORD;
    item   RECORD;
    week   INT;
    n      INT;
    day    DATE;
    starts TIMESTAMPTZ;
    new_id INT;
    topics TEXT[];
BEGIN
    SELECT timezone INTO tz FROM auth.users WHERE user_id = uid;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Пользователь с user_id = % не найден', uid;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = tz) THEN
        tz := 'Europe/Kyiv';
    END IF;
    IF EXISTS (SELECT 1 FROM planning.plans
               WHERE owner_id = uid
                 AND extract(microseconds FROM created_at)::BIGINT % 1000000 = 424242) THEN
        RAISE EXCEPTION 'Тестовые данные уже добавлены. Сначала запустите remove_test_data.sql';
    END IF;

    today  := (now() AT TIME ZONE tz)::DATE;
    monday := date_trunc('week', today)::DATE;

    INSERT INTO planning.plans (owner_id, title, description, created_at)
    VALUES (uid, 'Вища математика', 'Підготовка до зимової сесії: похідні, інтеграли, ряди.', mark)
    RETURNING plan_id INTO math;
    INSERT INTO planning.plans (owner_id, title, description, created_at)
    VALUES (uid, 'Англійська мова B2', 'Розмовна практика, читання та словниковий запас.', mark)
    RETURNING plan_id INTO eng;
    INSERT INTO planning.plans (owner_id, title, description, created_at)
    VALUES (uid, 'Програмування на Python', 'Лекції, лабораторні роботи та власний проєкт.', mark)
    RETURNING plan_id INTO py;

    -- Занятия: 8 прошедших недель, текущая и следующая
    FOR slot IN
        SELECT * FROM (VALUES
            (1, math, 0, TIME '18:00', 90,  'lecture',    'Лекція'),
            (2, math, 2, TIME '17:00', 90,  'practice',   'Практика'),
            (3, math, 5, TIME '11:00', 60,  'self_study', 'Самостійна робота'),
            (4, eng,  1, TIME '19:00', 60,  'practice',   'Розмовний клуб'),
            (5, eng,  3, TIME '19:30', 45,  'reading',    'Читання'),
            (6, py,   4, TIME '16:00', 90,  'lecture',    'Лекція'),
            (7, py,   6, TIME '15:00', 120, 'practice',   'Лабораторна')
        ) AS s(no, plan_id, weekday, at, minutes, kind, label)
    LOOP
        topics := CASE
            WHEN slot.plan_id = math THEN ARRAY['границі', 'похідна', 'застосування похідної',
                'первісна', 'визначений інтеграл', 'невласні інтеграли', 'числові ряди',
                'степеневі ряди', 'диференціальні рівняння', 'повторення']
            WHEN slot.plan_id = eng THEN ARRAY['travel', 'work and career', 'technology',
                'health', 'environment', 'education', 'media', 'culture', 'money', 'review']
            ELSE ARRAY['типи даних', 'функції', 'колекції', 'файли', 'класи',
                'винятки', 'тестування', 'бази даних', 'asyncio', 'проєкт']
        END;

        FOR week IN -8..1 LOOP
            n      := week + 9;
            day    := monday + week * 7 + slot.weekday;
            starts := (day + slot.at) AT TIME ZONE tz;

            INSERT INTO planning.study_sessions
                (plan_id, title, activity_type, start_time, duration_minutes, created_at)
            VALUES (slot.plan_id, slot.label || ': ' || topics[n],
                    slot.kind::planning.activity_type, starts, slot.minutes, mark)
            RETURNING study_session_id INTO new_id;

            -- Выполнено не всё: чтение заметно отстаёт, остальное пропущено изредка
            IF starts + make_interval(mins => slot.minutes) <= now()
               AND (CASE WHEN slot.kind = 'reading' THEN n % 3 = 0
                         ELSE (n + slot.no) % 5 <> 0 END) THEN
                INSERT INTO progress.completions
                    (plan_id, item_type, item_id, title, item_kind, planned_minutes,
                     actual_minutes, scheduled_at, completed_by, completed_at)
                VALUES (slot.plan_id, 'session', new_id, slot.label || ': ' || topics[n],
                        slot.kind, slot.minutes,
                        slot.minutes + (ARRAY[-25, -10, 0, 10, -15, 15, -30])[1 + (n * 3 + slot.no) % 7],
                        starts, uid, starts + make_interval(mins => slot.minutes));
            END IF;
        END LOOP;
    END LOOP;

    -- События и дедлайны; done - через сколько дней после даты отмечено (NULL: не отмечено)
    FOR item IN
        SELECT * FROM (VALUES
            (math, 'Контрольна робота: похідні',        'test',     -30, 0),
            (math, 'Здати типовий розрахунок №1',       'deadline', -21, -1),
            (math, 'Здати типовий розрахунок №2',       'deadline',  -5, NULL),
            (math, 'Екзамен з вищої математики',        'exam',      20, NULL),
            (eng,  'Здати есе «My future career»',      'deadline', -16, 2),
            (eng,  'Пробний тест B2',                   'test',     -9, 0),
            (eng,  'Словниковий диктант',               'test',       5, NULL),
            (py,   'Модульна контрольна',               'test',     -14, 0),
            (py,   'Здати лабораторні №1-3',            'deadline',  -8, -2),
            (py,   'Захист курсового проєкту',          'deadline',  12, NULL)
        ) AS e(plan_id, title, kind, due, done)
    LOOP
        day := today + item.due;
        INSERT INTO planning.events (plan_id, title, event_type, event_date, created_at)
        VALUES (item.plan_id, item.title, item.kind::planning.event_type, day, mark)
        RETURNING event_id INTO new_id;

        IF item.done IS NOT NULL THEN
            INSERT INTO progress.completions
                (plan_id, item_type, item_id, title, item_kind, scheduled_date,
                 completed_by, completed_at)
            VALUES (item.plan_id, 'event', new_id, item.title, item.kind, day, uid,
                    LEAST(((day + item.done) + TIME '14:00') AT TIME ZONE tz, now()));
        END IF;
    END LOOP;

    -- Задания: due и done - дни от сегодня; plan_id NULL - личное задание
    FOR item IN
        SELECT * FROM (VALUES
            (math, 'Розв''язати задачі на похідні',          'done',        -27, -28, 80),
            (math, 'Конспект: методи інтегрування',          'done',        -18, -19, 55),
            (math, 'Типовий розрахунок: інтеграли',          'done',        -12, -10, 150),
            (math, 'Повторити ознаки збіжності рядів',       'done',          0,  -1, 45),
            (math, 'Задачі на числові ряди',                 'not_started',  -3, NULL, NULL),
            (math, 'Підготувати шпаргалку з формулами',      'in_progress',   6, NULL, NULL),
            (math, 'Білети до екзамену: 1-15',               'not_started',  15, NULL, NULL),
            (eng,  'Вивчити 50 слів на тему Technology',     'done',        -20, -20, 40),
            (eng,  'Написати чернетку есе',                  'done',        -18, -15, 70),
            (eng,  'Прочитати статтю з The Guardian',        'not_started',  -6, NULL, NULL),
            (eng,  'Прослухати два епізоди подкасту',        'postponed',    -2, NULL, NULL),
            (eng,  'Повторити умовні речення',               'postponed',     8, NULL, NULL),
            (py,   'Лабораторна №1: калькулятор',            'done',        -23, -24, 95),
            (py,   'Лабораторна №2: робота з файлами',       'done',        -15, -16, 110),
            (py,   'Лабораторна №3: класи',                  'done',         -9,  -9, 130),
            (py,   'Написати тести для проєкту',             'in_progress',   4, NULL, NULL),
            (py,   'Оформити README проєкту',                'not_started',  10, NULL, NULL),
            (NULL, 'Записатися в бібліотеку',                'done',         -7,  -6, 20),
            (NULL, 'Скласти розклад на сесію',               'done',          1,   0, 30),
            (NULL, 'Розібрати нотатки за тиждень',           'done',         -2,  -2, 35),
            (NULL, 'Оновити резюме',                         'postponed',    -4, NULL, NULL),
            (NULL, 'Купити зошити та ручки',                 'not_started',   2, NULL, NULL)
        ) AS t(plan_id, title, status, due, done, minutes)
    LOOP
        INSERT INTO progress.tasks
            (plan_id, title, status, due_date, actual_minutes, created_by, created_at)
        VALUES (item.plan_id, item.title, item.status::progress.task_status,
                today + item.due, item.minutes, uid, mark)
        RETURNING task_id INTO new_id;

        INSERT INTO progress.task_status_history (task_id, new_status, changed_by, changed_at)
        VALUES (new_id, 'not_started', uid, mark);

        IF item.status <> 'not_started' THEN
            INSERT INTO progress.task_status_history
                (task_id, old_status, new_status, changed_by, changed_at)
            VALUES (new_id, 'not_started', item.status::progress.task_status, uid,
                    LEAST(((today + COALESCE(item.done, -3)) + TIME '12:00') AT TIME ZONE tz, now()));
        END IF;
    END LOOP;

    INSERT INTO progress.goals (plan_id, title, metric, target_value, deadline, created_at)
    VALUES
        (math, '45 годин математики до екзамену', 'study_hours',        45, today + 20, mark),
        (math, 'Пройти 25 занять',                'completed_sessions', 25, today + 40, mark),
        (eng,  'Виконати 85% плану з англійської', 'completion_percent', 85, today + 18, mark),
        (py,   'Закрити 4 завдання з Python',     'completed_tasks',     4, today + 14, mark);

    RAISE NOTICE 'Тестовые данные добавлены пользователю %', uid;
END
$seed$;

COMMIT;
