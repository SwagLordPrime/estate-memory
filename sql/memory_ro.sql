-- Run once after schema creation as the database owner.
-- Default example database and owner are both named memory.
-- The example uses the container's local socket. It sets no login credential.
-- Remote TCP access to this role needs separately managed authentication.
CREATE ROLE memory_ro LOGIN;
GRANT CONNECT ON DATABASE memory TO memory_ro;
GRANT USAGE ON SCHEMA public TO memory_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO memory_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE memory IN SCHEMA public GRANT SELECT ON TABLES TO memory_ro;
\du
