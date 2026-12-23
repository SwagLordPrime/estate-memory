-- Run as memory_ro with ON_ERROR_STOP=1 after schema/role creation.
-- Expected: a count, then a permission-denied error and nonzero psql exit.
-- Run only in the isolated example database: a successful DELETE is a failed check.
SELECT count(*) AS docs_visible FROM docs;
DELETE FROM docs WHERE path = 'this-row-does-not-exist';
