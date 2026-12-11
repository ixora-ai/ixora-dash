// Creates the two MongoDB logins the dash agents use, in the database dash.
//
//   dash_ctx_ro  reads every collection of dash. The agents' search and read
//                tools run on it.
//   dash_ctx_rw  reads dash.context, and reads, adds and changes documents in
//                dash.queries and dash.views (role dash_ctx_writer). The
//                agents' save tools run on it.
//
// These grants are what limit the agents in MongoDB: neither login can change
// the context, and dash_ctx_rw cannot delete a document, drop a collection or
// change an index.
//
// Run it as root with scripts/mongo_exec.sh. mongosh reads the two passwords
// from DASH_CTX_RO_PASSWORD and DASH_CTX_RW_PASSWORD in the container's
// environment. Running it again changes nothing except the passwords.

const ro = process.env.DASH_CTX_RO_PASSWORD;
const rw = process.env.DASH_CTX_RW_PASSWORD;
if (!ro || !rw) {
  throw new Error("DASH_CTX_RO_PASSWORD and DASH_CTX_RW_PASSWORD must be set in the container");
}

const dash = db.getSiblingDB("dash");

// Exactly the actions the save tools use: an upsert needs find, insert and
// update.
const writerPrivileges = [
  { resource: { db: "dash", collection: "context" }, actions: ["find"] },
  { resource: { db: "dash", collection: "queries" }, actions: ["find", "insert", "update"] },
  { resource: { db: "dash", collection: "views" }, actions: ["find", "insert", "update"] },
];
if (dash.getRole("dash_ctx_writer") === null) {
  dash.createRole({ role: "dash_ctx_writer", privileges: writerPrivileges, roles: [] });
} else {
  dash.updateRole("dash_ctx_writer", { privileges: writerPrivileges, roles: [] });
}

function login(user, pwd, roles) {
  if (dash.getUser(user) === null) {
    dash.createUser({ user, pwd, roles });
  } else {
    dash.updateUser(user, { pwd, roles });
  }
}
login("dash_ctx_ro", ro, [{ role: "read", db: "dash" }]);
login("dash_ctx_rw", rw, [{ role: "dash_ctx_writer", db: "dash" }]);

print("Logins dash_ctx_ro and dash_ctx_rw are set.");
