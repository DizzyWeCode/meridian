-- MERIDIAN 999 — negative test: the taint vocabulary is closed, and C is kept
--
-- Run with:  make db-check
-- This file is not a migration. It asserts invariants and exits non-zero if one
-- is broken, which makes it usable directly in CI.
--
-- Expectation:
--   * taint='C' is ACCEPTED — credential findings are retained, not dropped;
--   * taint='Z' is REJECTED — the vocabulary is still closed.
-- If either insert misbehaves we raise an uncaught exception, so psql (with
-- ON_ERROR_STOP=1) fails the make target.

DO $$
DECLARE
    ws uuid;
    c_id uuid;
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
        )
        RETURNING id INTO c_id;
        -- If we reach here the CHECK constraint is missing or was narrowed.
    EXCEPTION
        WHEN check_violation THEN
            RAISE EXCEPTION
                'FAIL: evidence with taint=C was rejected; credential findings would be dropped';
    END;

    DELETE FROM evidence WHERE id = c_id;
    RAISE NOTICE 'OK: taint=C accepted by CHECK constraint';

    -- Belt and braces: an out-of-vocabulary taint must still be rejected.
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
