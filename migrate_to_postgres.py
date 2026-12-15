"""Copy the local auction database into a new, empty PostgreSQL database.

Set DATABASE_URL to the Supabase Session Pooler URL before running this file.
The destination may contain the fresh schema and bootstrap admin created by
app.py, but it must not contain player/team/bid data.
"""
import os
import sqlite3
import sys


if not os.environ.get("DATABASE_URL"):
    sys.exit("Set DATABASE_URL to the new PostgreSQL connection URL first.")

# Importing app initializes the PostgreSQL schema and creates its bootstrap admin.
import app as backend  # noqa: E402


TABLES = {
    "users": ("id", "role", "name", "phone", "password_hash", "created_at"),
    "teams": ("id", "user_id", "team_name", "status", "purse"),
    "players": ("id", "user_id", "category", "age", "notes", "status",
                "base_price", "auction_status", "team_id", "sold_price", "sold_at", "notified",
                "image_data", "image_mime"),
    "bids": ("id", "player_id", "team_id", "amount", "created_at"),
    "settings": ("key", "value"),
}


def main():
    source_path = os.environ.get("AUCTION_DB", backend.DB_PATH)
    if not os.path.isfile(source_path):
        sys.exit(f"SQLite source database not found: {source_path}")

    source = sqlite3.connect(f"file:{os.path.abspath(source_path)}?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    destination = backend.connect()
    try:
        existing = {
            "players": destination.execute("SELECT COUNT(*) FROM players").fetchone()[0],
            "teams": destination.execute("SELECT COUNT(*) FROM teams").fetchone()[0],
            "bids": destination.execute("SELECT COUNT(*) FROM bids").fetchone()[0],
            "non_admin_users": destination.execute(
                "SELECT COUNT(*) FROM users WHERE role<>'admin'").fetchone()[0],
        }
        if any(existing.values()):
            sys.exit("Refusing to overwrite a PostgreSQL database that already has auction data.")

        records = {table: source.execute(f"SELECT * FROM {table}").fetchall() for table in TABLES}
        admins = [row for row in records["users"] if row["role"] == "admin"]
        if not admins:
            sys.exit("The SQLite source has no admin account to migrate.")
        primary_admin_id = admins[0]["id"]

        with backend.tx(destination):
            # Remove only the bootstrap admin created by app.init_db(); all other
            # destination rows were checked above and the migration is atomic.
            destination.execute("DELETE FROM users WHERE role='admin'")

            for table, columns in TABLES.items():
                if table == "users":
                    rows = []
                    for row in records[table]:
                        values = dict(row)
                        if values["id"] == primary_admin_id:
                            values["phone"] = backend.ADMIN_LOGIN
                            values["password_hash"] = backend.generate_password_hash(backend.ADMIN_PASSWORD)
                        rows.append(values)
                else:
                    rows = [dict(row) for row in records[table]]

                if not rows:
                    continue
                fields = ", ".join(columns)
                placeholders = ", ".join("?" for _ in columns)
                assignments = ", ".join(f"{column}=excluded.{column}"
                                         for column in columns if column not in ("id", "key"))
                conflict_key = "key" if table == "settings" else "id"
                statement = (f"INSERT INTO {table} ({fields}) VALUES ({placeholders}) "
                             f"ON CONFLICT({conflict_key}) DO UPDATE SET {assignments}"
                             if assignments else
                             f"INSERT INTO {table} ({fields}) VALUES ({placeholders}) "
                             f"ON CONFLICT({conflict_key}) DO NOTHING")
                for row in rows:
                    destination.execute(statement, tuple(row[column] for column in columns))

            # Explicitly imported IDs must advance each identity sequence.
            for table in ("users", "teams", "players", "bids"):
                destination.execute(
                    "SELECT setval(pg_get_serial_sequence(?, 'id'), "
                    f"GREATEST(COALESCE((SELECT MAX(id) FROM {table}), 1), 1), true)",
                    (table,))

            destination.execute(
                "UPDATE settings SET value=CAST(CAST(value AS INTEGER)+1 AS TEXT) WHERE key='version'")

        print("Migration complete. Imported:")
        for table in TABLES:
            count = destination.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"  {table}: {count}")
        print(f"Admin login ID: {backend.ADMIN_LOGIN}")
    finally:
        source.close()
        destination.close()


if __name__ == "__main__":
    main()
