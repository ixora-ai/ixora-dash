-- Creates the two logins the dash agents use, and the dash schema.
--
--   dash_ro   reads public and dash. The Analyst runs on it.
--   dash_eng  owns the dash schema and reads public. The Engineer runs on it.
--
-- These grants are the real boundary of what the agents can do: the agents'
-- tools send whatever SQL the model writes, and the database refuses what the
-- login may not do.
--
-- Run it as a superuser in the acme database, after scripts/generate_data.py
-- has created the tables. psql reads the two passwords from the environment
-- variables DASH_RO_PASSWORD and DASH_ENG_PASSWORD (\getenv needs psql 15 or
-- later). Running it again changes nothing except the passwords.
--
--   psql -X -v ON_ERROR_STOP=1 -d acme -f scripts/roles.sql

\set ON_ERROR_STOP on
\getenv ro_pw DASH_RO_PASSWORD
\getenv eng_pw DASH_ENG_PASSWORD
\if :{?ro_pw}
\else
  DO $$ BEGIN RAISE EXCEPTION 'DASH_RO_PASSWORD is not set in the environment of psql'; END $$;
\endif
\if :{?eng_pw}
\else
  DO $$ BEGIN RAISE EXCEPTION 'DASH_ENG_PASSWORD is not set in the environment of psql'; END $$;
\endif

SELECT 'CREATE ROLE dash_ro LOGIN'
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dash_ro') \gexec
SELECT 'CREATE ROLE dash_eng LOGIN'
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dash_eng') \gexec
ALTER ROLE dash_ro LOGIN PASSWORD :'ro_pw';
ALTER ROLE dash_eng LOGIN PASSWORD :'eng_pw';

-- Nobody but the owner creates objects in public, and the agents' logins get
-- no temporary tables.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SELECT format('REVOKE TEMPORARY ON DATABASE %I FROM PUBLIC', current_database()) \gexec

-- public: both logins read the company data and nothing else.
GRANT USAGE ON SCHEMA public TO dash_ro, dash_eng;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO dash_ro, dash_eng;
-- Tables the superuser adds to public later are readable too.
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO dash_ro, dash_eng;

-- dash: the Engineer's schema. dash_eng owns it and everything it creates
-- there; dash_ro reads all of it, including views created later.
CREATE SCHEMA IF NOT EXISTS dash AUTHORIZATION dash_eng;
ALTER SCHEMA dash OWNER TO dash_eng;
GRANT USAGE ON SCHEMA dash TO dash_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA dash TO dash_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE dash_eng IN SCHEMA dash GRANT SELECT ON TABLES TO dash_ro;

-- The Engineer's unqualified names land in dash; the Analyst sees both schemas.
ALTER ROLE dash_eng SET search_path = dash, public;
ALTER ROLE dash_ro SET search_path = public, dash;
