// Prepare the replica set, the logins and the projection collections. It can run again.
// It shares the network of mongod, because the first login can only be created from localhost.

const admin = db.getSiblingDB("admin");
const data = db.getSiblingDB("careevidence");
const { MONGO_ADMIN_PASSWORD, MONGO_APP_PASSWORD, MONGO_SEARCH_PASSWORD } = process.env;

function signIn() {
  try {
    admin.auth("careevidence_admin", MONGO_ADMIN_PASSWORD);
    return true;
  } catch {
    return false;
  }
}

function waitForPrimary() {
  for (let i = 0; i < 60; i++) {
    if (db.hello().isWritablePrimary) return;
    sleep(500);
  }
  throw new Error("The replica set has no primary.");
}

if (!signIn()) {
  try {
    rs.initiate({ _id: "rs0", members: [{ _id: 0, host: "mongo:27017" }] });
  } catch (error) {
    if (error.codeName !== "AlreadyInitialized") throw error;
  }
  waitForPrimary();
  admin.createUser({ user: "careevidence_admin", pwd: MONGO_ADMIN_PASSWORD, roles: ["root"] });
  if (!signIn()) throw new Error("The administrator cannot sign in.");
}
waitForPrimary();

const existing = data.getCollectionNames();
for (const name of ["projection_entity", "projection_record"]) {
  if (!existing.includes(name)) data.createCollection(name);
}
data.projection_record.createIndex({ tenant_id: 1, patient_id: 1, entity_id: 1 });
data.projection_record.createIndex({ tenant_id: 1, patient_id: 1, kind: 1 });
data.projection_entity.createIndex({ tenant_id: 1, patient_id: 1, entity_id: 1 }, { unique: true });

// The same rights as in PostgreSQL: an entity stays, because its version stops a late event.
const grants = {
  projection_entity: ["find", "insert", "update"],
  projection_record: ["find", "insert", "remove"],
};
const privileges = Object.entries(grants).map(([collection, actions]) => ({
  resource: { db: "careevidence", collection },
  actions,
}));
if (data.getRole("projection_writer")) data.updateRole("projection_writer", { privileges });
else data.createRole({ role: "projection_writer", privileges, roles: [] });

function saveUser(database, user, pwd, role) {
  if (database.getUser(user)) database.updateUser(user, { pwd, roles: [role] });
  else database.createUser({ user, pwd, roles: [role] });
}
saveUser(data, "careevidence_app", MONGO_APP_PASSWORD, "projection_writer");
saveUser(admin, "careevidence_search", MONGO_SEARCH_PASSWORD, "searchCoordinator");
