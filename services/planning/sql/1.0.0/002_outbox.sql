-- Вихідні події planning для брокера повідомлень (шаблон transactional outbox).
-- Подія записується в одній транзакції зі зміною даних, а відправляється пізніше.
-- На вже створеному томі застосовується вручну, один раз.

BEGIN;

CREATE TABLE planning.outbox (
    event_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_type   VARCHAR(50) NOT NULL,   -- plan.deleted, session.deleted, event.deleted
    payload      JSONB NOT NULL,         -- ідентифікатори плану та видаленого об'єкта
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    published_at TIMESTAMPTZ             -- порожньо, доки подію не відправлено
);
-- Черга невідправлених
CREATE INDEX idx_outbox_unpublished ON planning.outbox(event_id) WHERE published_at IS NULL;

COMMIT;
