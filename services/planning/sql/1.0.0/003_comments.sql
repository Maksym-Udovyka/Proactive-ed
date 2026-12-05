-- Коментарі до плану, занять і подій; відповіді в один рівень.
-- Якщо study_session_id та event_id порожні, це коментар до самого плану.
-- На вже створеному томі застосовується вручну, один раз.

BEGIN;

CREATE TABLE planning.comments (
    comment_id       INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plan_id          INT NOT NULL REFERENCES planning.plans(plan_id) ON DELETE CASCADE,
    study_session_id INT REFERENCES planning.study_sessions(study_session_id) ON DELETE CASCADE,
    event_id         INT REFERENCES planning.events(event_id) ON DELETE CASCADE,
    parent_id        INT REFERENCES planning.comments(comment_id) ON DELETE CASCADE,
    author_id        INT NOT NULL REFERENCES auth.users(user_id) ON DELETE CASCADE,
    body             VARCHAR(1000) NOT NULL CHECK (btrim(body) <> ''),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- коментар не може стосуватися заняття й події одночасно
    CHECK (study_session_id IS NULL OR event_id IS NULL)
);
CREATE INDEX idx_comments_plan_id    ON planning.comments(plan_id, created_at);
CREATE INDEX idx_comments_session_id ON planning.comments(study_session_id);
CREATE INDEX idx_comments_event_id   ON planning.comments(event_id);
CREATE INDEX idx_comments_parent_id  ON planning.comments(parent_id);
CREATE INDEX idx_comments_author_id  ON planning.comments(author_id);

COMMIT;
