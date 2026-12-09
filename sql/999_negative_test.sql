-- MERIDIAN 999 — negative test: the schema must reject Tier C evidence
--
-- Run with:  make db-check
-- This file is not a migration. It asserts an invariant and exits non-zero if the
-- invariant is broken, which makes it usable directly in CI.
--
-- Expectation: inserting evidence with taint='C' raises check_violation, which we
-- catch and report as OK. If the insert *succeeds*, we raise an uncaught exception
-- so psql (with ON_ERROR_STOP=1) fails the make target.

DO $$
DECLARE
    ws uuid;
BEGIN
    SELECT id INTO ws FROM workspace ORDER BY created_at LIMIT 1;

    IF ws IS NULL THEN
        RAISE NOTICE 'SKIP: no workspace row; run `make seed` first';
        RETURN;
    END IF;

    BEGIN
        INSERT INTO evidence (
            workspace_id, sha256, size_bytes, taint, storage_path
        ) VALUES (
            ws,
            repeat('c', 64),
            1,
            'C',
            'cas/cc/cc/' || repeat('c', 64)
        );
        -- If we reach here the CHECK constraint is missing or was weakened.
        RAISE EXCEPTION 'FAIL: evidence with taint=C was accepted';
    EXCEPTION
        WHEN check_violation THEN
            RAISE NOTICE 'OK: taint=C rejected by CHECK constraint';
    END;

    -- Belt and braces: an out-of-vocabulary taint must also be rejected.
    BEGIN
        INSERT INTO evidence (
            workspace_id, sha256, size_bytes, taint, storage_path
        ) VALUES (
            ws,
            repeat('d', 64),
            1,
            'Z',
            'cas/dd/dd/' || repeat('d', 64)
        );
        RAISE EXCEPTION 'FAIL: evidence with taint=Z was accepted';
    EXCEPTION
        WHEN check_violation THEN
            RAISE NOTICE 'OK: taint=Z rejected by CHECK constraint';
    END;
END
$$;
