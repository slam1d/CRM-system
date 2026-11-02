CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS companies (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, contact TEXT NOT NULL,
 email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
 owner_id INTEGER NOT NULL REFERENCES staff(id)
);
CREATE TABLE IF NOT EXISTS deals (
 id INTEGER PRIMARY KEY, company_id INTEGER NOT NULL REFERENCES companies(id),
 owner_id INTEGER NOT NULL REFERENCES staff(id), title TEXT NOT NULL,
 stage TEXT NOT NULL DEFAULT 'discovery' CHECK(stage IN ('discovery','proposal','negotiation','won','lost')),
 note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS proposals (
 id INTEGER PRIMARY KEY, deal_id INTEGER NOT NULL REFERENCES deals(id),
 version INTEGER NOT NULL, discount INTEGER NOT NULL CHECK(discount BETWEEN 0 AND 50),
 total INTEGER NOT NULL CHECK(total > 0),
 status TEXT NOT NULL CHECK(status IN ('pending','approved','returned')),
 review_note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(deal_id,version)
);
CREATE TABLE IF NOT EXISTS proposal_items (
 id INTEGER PRIMARY KEY, proposal_id INTEGER NOT NULL REFERENCES proposals(id),
 title TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity > 0),
 price INTEGER NOT NULL CHECK(price > 0)
);
CREATE TABLE IF NOT EXISTS projects (
 id INTEGER PRIMARY KEY, deal_id INTEGER NOT NULL UNIQUE REFERENCES deals(id),
 proposal_id INTEGER NOT NULL UNIQUE REFERENCES proposals(id),
 coordinator_id INTEGER NOT NULL REFERENCES staff(id),
 stage TEXT NOT NULL DEFAULT 'preparation' CHECK(stage IN ('preparation','design','production','installation','done')),
 deadline TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS project_tasks (
 id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id),
 title TEXT NOT NULL, due TEXT NOT NULL, completed INTEGER NOT NULL DEFAULT 0 CHECK(completed IN (0,1))
);
CREATE TABLE IF NOT EXISTS payments (
 id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id),
 amount INTEGER NOT NULL CHECK(amount > 0), reference TEXT NOT NULL UNIQUE,
 author_id INTEGER NOT NULL REFERENCES staff(id), created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY, deal_id INTEGER NOT NULL REFERENCES deals(id),
 author_id INTEGER NOT NULL REFERENCES staff(id), message TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS companies_owner ON companies(owner_id);
CREATE INDEX IF NOT EXISTS deals_owner ON deals(owner_id);
CREATE INDEX IF NOT EXISTS proposals_deal ON proposals(deal_id);
CREATE INDEX IF NOT EXISTS projects_coordinator ON projects(coordinator_id);
CREATE INDEX IF NOT EXISTS tasks_project ON project_tasks(project_id);
CREATE INDEX IF NOT EXISTS events_deal ON events(deal_id);
