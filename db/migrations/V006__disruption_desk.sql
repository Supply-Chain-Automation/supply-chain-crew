-- V006: Disruption Desk (web UI + API): people and roles, crew runs and their live event log, who decided an approval,
-- idempotent decisions, manual reminders and one read view for the event list.
-- Idempotent like V002-V005 (applied by tools/migrate.py; also safe to run by hand twice).
-- Nothing here weakens an existing guard: approvals_guard() is re-created with ONE extra rule (decided_by_user is write-once)
-- and approval_decide() is still the only place a decision is made.

-- ---------------------------------------------------------------- users
CREATE TABLE IF NOT EXISTS users (
    id             BIGSERIAL PRIMARY KEY,
    email          TEXT NOT NULL UNIQUE CHECK (email = lower(email) AND email ~ '^[^@[:space:]]+@[^@[:space:]]+$'),
    name           TEXT NOT NULL CHECK (length(btrim(name)) > 0),
    role           TEXT NOT NULL CHECK (role IN ('analyst', 'ops_manager', 'head_scm', 'cfo', 'buyer', 'planner', 'admin', 'auditor')),
    approver_level TEXT REFERENCES approval_levels (name),     -- NULL for people who cannot decide approvals
    password_hash  TEXT NOT NULL,                              -- pbkdf2_sha256$iterations$salt_hex$hash_hex (stdlib hashlib.pbkdf2_hmac)
    active         BOOLEAN NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (role NOT IN ('ops_manager', 'head_scm', 'cfo') OR approver_level IS NOT NULL),
    CHECK (role IN ('ops_manager', 'head_scm', 'cfo') OR approver_level IS NULL)
);

-- DEVELOPMENT ACCOUNTS ONLY: one per role, password "demo". They exist so a fresh clone can log in. Deactivate or delete them
-- (UPDATE users SET active = FALSE WHERE email LIKE '%@aravalli.local') before pointing this database at anything real.
INSERT INTO users (email, name, role, approver_level, password_hash) VALUES
    ('analyst@aravalli.local', 'Demo Analyst', 'analyst', NULL, 'pbkdf2_sha256$120000$552b64de0fd722b976a8d2f8c429fa87$daae5531d6acf8e5803e615b08c9cbf49970e461c2e825c3e964c3a607f19675'),
    ('ops_manager@aravalli.local', 'Demo Operations Manager', 'ops_manager', 'Operations Manager - Procurement', 'pbkdf2_sha256$120000$be8bd9cc78e6bd5cfeebe2cefd422991$d63203103d7dc32bf70f89aa2c252e8138da4b77bdbef7737842f07df5e579f0'),
    ('head_scm@aravalli.local', 'Demo Head of SCM', 'head_scm', 'Head of Supply Chain Management', 'pbkdf2_sha256$120000$41c874befb12c6cf85c13b0e9817ffa8$5934128bcd8190341d7654d432a7cefcdb42a15afe59bb0901c282dd830d3cc7'),
    ('cfo@aravalli.local', 'Demo CFO', 'cfo', 'Chief Financial Officer', 'pbkdf2_sha256$120000$94a8deb099ed76772d55385512aa25e9$f01a791b0055c16a0fee4e76dba6c56324d9356e0ca35bd7a14ae261029ff0d1'),
    ('buyer@aravalli.local', 'Demo Buyer', 'buyer', NULL, 'pbkdf2_sha256$120000$b51bee346424480dd443d5c320f7b633$074c9293defb9fc6993ffa796fdeb8f527c23af3eadf9dcc711f412421f152c9'),
    ('planner@aravalli.local', 'Demo Planner', 'planner', NULL, 'pbkdf2_sha256$120000$cf82b7dbfb269f634136c51c31706380$a802f95427e3b35c8d09f1511028ce5259432dd8625c3d4ee04040ea3cf12c88'),
    ('admin@aravalli.local', 'Demo Admin', 'admin', NULL, 'pbkdf2_sha256$120000$b738b861b4482aa38ceacc95861f4653$3f841daf3598e5b412c36c7b1e5fdd37314dbacd5a15f991581d70a9c75fd8aa'),
    ('auditor@aravalli.local', 'Demo Auditor', 'auditor', NULL, 'pbkdf2_sha256$120000$b01a10bedc5cf16607f31100c37234dd$1f80734971193c917483dc1aa79202ab3ff6ca136e209db49e63e718966b63c2')
ON CONFLICT (email) DO NOTHING;

-- ---------------------------------------------------------------- crew runs and their event log
CREATE TABLE IF NOT EXISTS runs (
    id          TEXT PRIMARY KEY DEFAULT replace(gen_random_uuid()::text, '-', ''),
    status      TEXT NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'STOPPED')),
    mode        TEXT NOT NULL CHECK (mode IN ('live', 'replay')),
    focus       TEXT NOT NULL DEFAULT '',
    demo        BOOLEAN NOT NULL DEFAULT FALSE,
    simulate_search_failure BOOLEAN NOT NULL DEFAULT FALSE,
    started_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    event_id    TEXT,
    summary     TEXT,
    error       TEXT,
    started_by  BIGINT REFERENCES users (id)
);
-- One run at a time, enforced by the database (the API turns the violation into 409 RUN_IN_PROGRESS).
CREATE UNIQUE INDEX IF NOT EXISTS uq_one_active_run ON runs ((TRUE)) WHERE status IN ('QUEUED', 'RUNNING');
CREATE INDEX IF NOT EXISTS idx_runs_started ON runs (started_at DESC);

CREATE TABLE IF NOT EXISTS run_events (
    seq    BIGSERIAL PRIMARY KEY,                    -- global, strictly increasing: `after=seq` pagination works across processes
    run_id TEXT NOT NULL REFERENCES runs (id),
    ts     TIMESTAMPTZ NOT NULL DEFAULT now(),
    kind   TEXT NOT NULL CHECK (kind IN ('preflight', 'search', 'recovery', 'sql', 'clause', 'agent', 'n8n', 'warn', 'done', 'log')),
    level  TEXT NOT NULL DEFAULT 'info' CHECK (level IN ('ok', 'info', 'warn', 'error')),
    agent  TEXT,
    family TEXT CHECK (family IN ('PORT_SHIPPING', 'WEATHER_DISASTER', 'TRADE_GEOPOLITICS', 'LABOUR', 'SUPPLIER_SPECIFIC',
                                  'MATERIALS_PRICE', 'INFRASTRUCTURE', 'HEALTH_SAFETY')),
    text   TEXT NOT NULL,
    data   JSONB
);
CREATE INDEX IF NOT EXISTS idx_run_events_run ON run_events (run_id, seq);

CREATE OR REPLACE FUNCTION run_events_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'run_events is append-only'; END $$;
DROP TRIGGER IF EXISTS trg_run_events_guard ON run_events;
CREATE TRIGGER trg_run_events_guard BEFORE UPDATE OR DELETE ON run_events FOR EACH ROW EXECUTE FUNCTION run_events_guard();

-- ---------------------------------------------------------------- who decided: a user id next to the level name
ALTER TABLE approvals ADD COLUMN IF NOT EXISTS decided_by_user BIGINT REFERENCES users (id);
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_approvals_decided_by_user') THEN
    ALTER TABLE approvals ADD CONSTRAINT ck_approvals_decided_by_user
      CHECK (decided_by_user IS NULL OR status IN ('APPROVED', 'REJECTED'));
  END IF;
END $$;

-- approvals_guard(): the V003 body unchanged, plus one rule: decided_by_user can be set once and never changed.
CREATE OR REPLACE FUNCTION approvals_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'approvals rows are never deleted'; END IF;
  IF NEW.event_id <> OLD.event_id OR NEW.opened_at <> OLD.opened_at OR NEW.required_rank <> OLD.required_rank THEN
    RAISE EXCEPTION 'approvals: event_id, opened_at and required_rank are immutable';
  END IF;
  IF OLD.status IN ('APPROVED', 'REJECTED') AND (NEW.status <> OLD.status OR NEW.decided_by IS DISTINCT FROM OLD.decided_by
        OR NEW.decided_at IS DISTINCT FROM OLD.decided_at OR NEW.current_rank <> OLD.current_rank) THEN
    RAISE EXCEPTION 'approvals: % is a terminal state', OLD.status;
  END IF;
  IF NEW.status <> OLD.status AND NOT (
       (OLD.status = 'PENDING'   AND NEW.status IN ('ESCALATED', 'APPROVED', 'REJECTED', 'HELD'))
    OR (OLD.status = 'ESCALATED' AND NEW.status IN ('APPROVED', 'REJECTED', 'HELD'))
    OR (OLD.status = 'HELD'      AND NEW.status IN ('APPROVED', 'REJECTED'))) THEN
    RAISE EXCEPTION 'illegal approvals transition % -> %', OLD.status, NEW.status;
  END IF;
  IF NEW.documents IS DISTINCT FROM OLD.documents AND OLD.documents IS NOT NULL THEN
    RAISE EXCEPTION 'approvals: generated documents are write-once';
  END IF;
  IF OLD.decided_by_user IS NOT NULL AND NEW.decided_by_user IS DISTINCT FROM OLD.decided_by_user THEN
    RAISE EXCEPTION 'approvals: decided_by_user is write-once';
  END IF;
  RETURN NEW;
END $$;

-- ---------------------------------------------------------------- idempotent decisions made by a signed-in person
CREATE TABLE IF NOT EXISTS decision_requests (
    idempotency_key TEXT PRIMARY KEY CHECK (length(idempotency_key) BETWEEN 1 AND 128),
    event_id        TEXT NOT NULL REFERENCES action_log (event_id),
    user_id         BIGINT NOT NULL REFERENCES users (id),
    decision        TEXT NOT NULL CHECK (decision IN ('APPROVE', 'REJECT')),
    outcome         TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- The signed-in person's approver_level is the actor handed to approval_decide(), so the ladder rules (never lower the
-- required authority, terminal states, no automatic approval) stay in ONE place. Same key + same request => the stored
-- outcome again and nothing is written twice; same key with a different request => KEY_REUSED.
CREATE OR REPLACE FUNCTION approval_decide_as(p_event TEXT, p_user BIGINT, p_decision TEXT, p_note TEXT, p_key TEXT) RETURNS TEXT
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE u users%ROWTYPE; prev decision_requests%ROWTYPE; outcome TEXT;
BEGIN
  IF p_key IS NULL OR length(p_key) NOT BETWEEN 1 AND 128 THEN RETURN 'BAD_KEY'; END IF;
  SELECT * INTO u FROM users WHERE id = p_user AND active;
  IF NOT FOUND THEN RETURN 'UNKNOWN_ACTOR'; END IF;
  IF u.role NOT IN ('ops_manager', 'head_scm', 'cfo') OR u.approver_level IS NULL THEN RETURN 'DENIED'; END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(p_key, 0));          -- two submits with one key run one after the other
  SELECT * INTO prev FROM decision_requests WHERE idempotency_key = p_key;
  IF FOUND THEN
    IF prev.event_id = p_event AND prev.user_id = p_user AND prev.decision = p_decision THEN RETURN prev.outcome; END IF;
    RETURN 'KEY_REUSED';
  END IF;
  outcome := approval_decide(p_event, u.approver_level, p_decision, p_note);
  IF outcome IN ('APPROVED', 'REJECTED') THEN
    UPDATE approvals SET decided_by_user = p_user WHERE event_id = p_event AND decided_by_user IS NULL;
  END IF;
  IF outcome <> 'UNKNOWN_EVENT' THEN
    INSERT INTO decision_requests (idempotency_key, event_id, user_id, decision, outcome) VALUES (p_key, p_event, p_user, p_decision, outcome);
  END IF;
  RETURN outcome;
END $$;

-- A person nudges the current approver: an audit row plus an outbox message; the automatic clock (reminded_at) is untouched.
CREATE OR REPLACE FUNCTION approval_remind(p_event TEXT, p_user BIGINT) RETURNS TEXT
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE r approvals%ROWTYPE; lvl TEXT; who TEXT;
BEGIN
  SELECT * INTO r FROM approvals WHERE event_id = p_event FOR UPDATE;
  IF NOT FOUND THEN RETURN 'UNKNOWN_EVENT'; END IF;
  IF r.status NOT IN ('PENDING', 'ESCALATED') THEN RETURN 'NOT_OPEN'; END IF;
  SELECT name INTO lvl FROM approval_levels WHERE rank = r.current_rank;
  SELECT name INTO who FROM users WHERE id = p_user;
  INSERT INTO approval_events (event_id, kind, to_rank, actor, note)
  VALUES (p_event, 'REMINDER', r.current_rank, COALESCE(who, 'user ' || p_user), 'manual reminder');
  INSERT INTO notification_outbox (kind, event_id, recipient, subject, body)
  VALUES ('REMINDER', p_event, lvl, 'Reminder: ' || p_event,
          COALESCE(who, 'A colleague') || ' asks for your decision on ' || p_event || '. It closes at '
          || to_char(r.deadline_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI') || ' UTC.');
  RETURN 'OK';
END $$;

-- ---------------------------------------------------------------- one read view for the event list and detail header
-- seconds_left is computed in the database so the browser clock never decides anything.
CREATE OR REPLACE VIEW v_event_overview AS
SELECT al.event_id, al.created_at, al.updated_at, al.action_type, al.severity, al.total_value_inr, al.approver,
       al.status AS delivery_status, al.last_error, al.payload,
       a.status AS approval_status, rl.name AS required_level, cl.name AS current_level, a.required_rank, a.current_rank,
       a.opened_at, a.deadline_at, a.reminded_at, a.escalations, a.decided_by, a.decided_at, a.decision_note, a.released_at,
       a.decided_by_user, du.name AS decided_by_name, (a.documents IS NOT NULL) AS documents_held,
       CASE WHEN a.status IN ('PENDING', 'ESCALATED') THEN GREATEST(0, floor(EXTRACT(EPOCH FROM (a.deadline_at - now()))))::int END AS seconds_left,
       COALESCE(p.window_minutes, 480) AS window_minutes,
       GREATEST(al.updated_at, a.decided_at, a.opened_at, a.level_started_at) AS last_change_at
FROM action_log al
LEFT JOIN approvals a        ON a.event_id = al.event_id
LEFT JOIN approval_levels rl ON rl.rank = a.required_rank
LEFT JOIN approval_levels cl ON cl.rank = a.current_rank
LEFT JOIN users du           ON du.id = a.decided_by_user
LEFT JOIN approval_policy p  ON p.severity = al.severity;

-- ---------------------------------------------------------------- grants
-- scm_ro reads everything the UI shows but never the password hashes.
REVOKE ALL ON users FROM scm_ro;
GRANT SELECT (id, email, name, role, approver_level, active, created_at) ON users TO scm_ro;
GRANT SELECT ON runs, run_events, decision_requests, v_event_overview TO scm_ro;

-- scm_audit is the only writer: it logs in people (reads the hash) and appends the run log.
GRANT SELECT ON users, runs, run_events, decision_requests, v_event_overview TO scm_audit;
GRANT INSERT ON runs, run_events TO scm_audit;
GRANT UPDATE (status, finished_at, event_id, summary, error) ON runs TO scm_audit;
GRANT USAGE, SELECT ON SEQUENCE run_events_seq_seq TO scm_audit;

REVOKE ALL ON FUNCTION approval_decide_as(TEXT, BIGINT, TEXT, TEXT, TEXT), approval_remind(TEXT, BIGINT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION approval_decide_as(TEXT, BIGINT, TEXT, TEXT, TEXT), approval_remind(TEXT, BIGINT) TO scm_audit;
