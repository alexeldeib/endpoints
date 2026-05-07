-- Reference schema — tables are created automatically by SQLAlchemy on startup.
-- Run this manually if you need to seed a fresh database outside the app.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TYPE submission_status AS ENUM (
    'COMPLIANCE_CHECKING',
    'REVIEW_PENDING',
    'FINALIZED',
    'PUBLISHED',
    'WITHDRAWN',
    'WITHDRAWN_INCOMPLETE',
    'EXPIRED',
    'SUPERSEDED'
);

CREATE TABLE IF NOT EXISTS runs (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         TEXT        NOT NULL,
    started_at      TIMESTAMP   NOT NULL,
    finished_at     TIMESTAMP   NOT NULL,
    expires_at      TIMESTAMP,
    pinned          BOOLEAN     NOT NULL DEFAULT FALSE,
    system_info     JSONB       NOT NULL,
    config          JSONB       NOT NULL,
    result_summary  JSONB       NOT NULL,
    archive_uri     TEXT        NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_runs_user_id ON runs (user_id);

CREATE TABLE IF NOT EXISTS submissions (
    id                                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                             TEXT        NOT NULL,
    created_at                          TIMESTAMP   NOT NULL DEFAULT NOW(),
    status                              submission_status NOT NULL DEFAULT 'COMPLIANCE_CHECKING',
    benchmark_version                   TEXT        NOT NULL,
    division                            TEXT        NOT NULL,
    availability                        TEXT        NOT NULL,
    early_publish                       BOOLEAN     NOT NULL DEFAULT FALSE,
    publication_cycle                   TEXT,
    target_availability_date            DATE,
    availability_qualified_at           TIMESTAMP,
    compliance_passed_at                TIMESTAMP,
    first_published_at                  TIMESTAMP,
    peer_review_started_at              TIMESTAMP,
    objection_resolution_started_at     TIMESTAMP,
    finalized_at                        TIMESTAMP,
    withdrawn_at                        TIMESTAMP,
    run_ids                             UUID[]      NOT NULL,
    archive_uri                         TEXT,
    pr_url                              TEXT,
    pr_number                           INT,

    CONSTRAINT valid_division     CHECK (division     IN ('standardized', 'serviced', 'rdi')),
    CONSTRAINT valid_availability CHECK (availability IN ('available', 'preview', 'rdi')),
    CONSTRAINT preview_requires_target CHECK (
        availability != 'preview' OR target_availability_date IS NOT NULL
    )
);

CREATE TABLE IF NOT EXISTS orgs (
    org_id   UUID    PRIMARY KEY DEFAULT gen_random_uuid(),
    org_name TEXT    NOT NULL UNIQUE,
    user_ids TEXT[]  NOT NULL DEFAULT '{}'
);

CREATE OR REPLACE FUNCTION check_user_id_registered()
RETURNS TRIGGER AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM orgs WHERE user_ids @> ARRAY[NEW.user_id]) THEN
        RAISE EXCEPTION 'user_id % is not registered in any organization', NEW.user_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER validate_run_user_id
BEFORE INSERT OR UPDATE ON runs
FOR EACH ROW EXECUTE FUNCTION check_user_id_registered();

CREATE TRIGGER validate_submission_user_id
BEFORE INSERT OR UPDATE ON submissions
FOR EACH ROW EXECUTE FUNCTION check_user_id_registered();

CREATE OR REPLACE FUNCTION check_run_ids_exist()
RETURNS TRIGGER AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM unnest(NEW.run_ids) AS rid
        WHERE NOT EXISTS (SELECT 1 FROM runs WHERE id = rid)
    ) THEN
        RAISE EXCEPTION 'run_ids contains one or more IDs that do not exist in the runs table';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER validate_run_ids
BEFORE INSERT OR UPDATE ON submissions
FOR EACH ROW EXECUTE FUNCTION check_run_ids_exist();
