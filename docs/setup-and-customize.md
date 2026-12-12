# Setup details and customizing Dash

This page covers what `scripts/setup.sh` does, how to change the context, the procedure or the data, how to use your own Postgres server, and how to remove Dash. To get Dash running, start with the [README](../README.md).

## What the setup script does

`scripts/setup.sh` prints each step as it runs it. It starts the containers `dash-pg` and `dash-mongo`, loads the data, creates the Postgres logins `dash_ro` and `dash_eng` and the MongoDB logins `dash_ctx_ro` and `dash_ctx_rw`, loads `context/` into MongoDB, stores a connection for each login on the instance, pushes the `dash-workflow` skill, applies the two agents and then applies the team. These are the CLI commands it runs:

```bash
ixora connections add dash_ro --type postgres --database-url postgres://dash_ro@dash-pg:5432/acme --password-stdin
ixora connections add dash_eng --type postgres --database-url postgres://dash_eng@dash-pg:5432/acme --access read_write --password-stdin
ixora connections add dash_ctx_ro --type mongodb --set uri='mongodb://dash_ctx_ro:${PASSWORD}@dash-mongo:27017/dash' --password-stdin
ixora connections add dash_ctx_rw --type mongodb --set uri='mongodb://dash_ctx_rw:${PASSWORD}@dash-mongo:27017/dash' --access read_write --password-stdin
ixora agents skills push skills/dash-workflow
ixora agents apply agents/analyst --yes
ixora agents apply agents/engineer --yes
ixora teams apply teams/dash
```

The MongoDB URI holds the reference `${PASSWORD}`, not the password. The CLI sends the value from `--password-stdin`, and the instance keeps it in its vault and puts it into the URI only when it starts the agent's MongoDB tools. When a connection already exists, the script sends its password again with `ixora connections update <name> --password-stdin` instead of adding it.

The connections are personal connections of the person who runs the script. The `--yes` flag lends them to the agents, so that everyone who may run the agents runs them on these connections.

You can run `scripts/setup.sh` again at any time. It reloads the data and the context, sends the passwords from `.env` again, and applies the manifests, and an unchanged manifest applies as `unchanged`. The queries and view notes the agents saved stay in MongoDB.

The script reads these settings from `.env` or the shell:

| Setting | What it sets |
|---|---|
| `IXORA_NETWORK` | The Docker or Podman network of your Ixora instance. The release compose file names it `ixora_default`, which is the default. If your instance does not run from the release compose file, find its network with `docker network ls`. |
| `COMPOSE` | The compose command. Set `COMPOSE="podman compose"` to use Podman. |
| `IXORA` | The CLI command and its global flags. Set `IXORA="ixora -i <instance>"` to target an instance other than your default one. |

## Change the context

To change what the agents know, edit the files in `context/` and load them again:

```bash
python3 scripts/load_context.py
```

The script upserts each file's document by its name and deletes the documents of files that are gone, so `context/` stays the source of truth. A new file needs front matter with its kind and a name no other file uses. The agents read the new context on their next search, without an apply. `python3 scripts/load_context.py --js -` prints the mongosh program the script runs and connects to nothing.

## Change the procedure

To change the procedure, edit `skills/dash-workflow/SKILL.md`, then push the skill and apply everything again. An agent pins the skill version it was applied with, and the team pins the agent versions, so all three need a new apply:

```bash
ixora agents skills push skills/dash-workflow
ixora agents apply agents/analyst --yes
ixora agents apply agents/engineer --yes
ixora teams apply teams/dash
```

Running `scripts/setup.sh` again does the same and reloads the data and the context as well.

## Change the data

To reload the data, run the generator again. It empties and refills the six tables in one transaction and leaves the `dash` schema, its views and the grants in place. With another seed you get another company of the same shape:

```bash
python3 scripts/generate_data.py --seed 7 --sql - |
  docker compose exec -T dash-pg psql -X -q -v ON_ERROR_STOP=1 -U postgres -d acme -f -
```

## Use your own Postgres server

To use your own Postgres server instead of the `dash-pg` container, create a database, then run the generator and `scripts/roles.sql` against it with `psql` on your path. The generator takes the connection from `--host`, `--port`, `--dbname` and `--user`, or from the `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` and `PGPASSWORD` variables. Then add the two Postgres connections with that server's address in `--database-url`.

```bash
python3 scripts/generate_data.py --host db.example.com --dbname acme --user admin
psql -X -h db.example.com -d acme -U admin -f scripts/roles.sql   # reads DASH_RO_PASSWORD and DASH_ENG_PASSWORD
```

## Remove Dash

Run the teardown script:

```bash
scripts/teardown.sh
```

The script deletes the team, the two agents, the skill and the four connections, then stops both containers and deletes their volumes. Deleting the MongoDB volume also deletes the saved queries and the view notes. Ixora archives agents and teams rather than erasing them, so their ids stay reserved, and `scripts/setup.sh` restores them before it applies again. The learnings stay on the instance.
