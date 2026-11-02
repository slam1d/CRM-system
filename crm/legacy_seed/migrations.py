from .db import BASE


def migrate_staff(connection):
    """Expand legacy roles without changing staff IDs or foreign-key references."""
    schema = connection.execute(
        "SELECT sql FROM sqlite_master WHERE name='staff'"
    ).fetchone()[0]
    if "'leader'" in schema:
        return
    connection.execute("PRAGMA foreign_keys=OFF")
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("""CREATE TABLE staff_new (
            id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            name TEXT NOT NULL, password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('manager','leader','coordinator','admin')),
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)))""")
        connection.execute("INSERT INTO staff_new SELECT * FROM staff")
        connection.execute("DROP TABLE staff")
        connection.execute("ALTER TABLE staff_new RENAME TO staff")
        if connection.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Migration failed foreign-key validation")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.execute("PRAGMA foreign_keys=ON")


def initialize_business(connection, demo):
    from .business_seed import populate

    connection.executescript((BASE / "business_schema.sql").read_text(encoding="utf-8"))
    if demo:
        connection.execute("BEGIN IMMEDIATE")
        if not connection.execute(
            "SELECT 1 FROM app_settings WHERE key='business_demo'"
        ).fetchone():
            populate(connection)
            connection.execute("INSERT INTO app_settings VALUES('business_demo','1')")
        if not connection.execute(
            "SELECT 1 FROM app_settings WHERE key='business_demo_activity_v1'"
        ).fetchone():
            from .demo_activity import populate_activity

            populate_activity(connection)
            connection.execute(
                "INSERT INTO app_settings VALUES('business_demo_activity_v1','1')"
            )
        connection.commit()
