"""Print non-sensitive row counts for the active local TherapAI profile."""

import sqlite3

from therapai.security.encryption import resolve_data_directory

database_path = resolve_data_directory() / "therapai.sqlite3"
connection = sqlite3.connect(database_path)
tables = {
    row[0]
    for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
}
counts = {
    table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    for table in ("check_ins", "conversations", "messages", "expression_observations")
    if table in tables
}
connection.close()
print({"database": str(database_path), "counts": counts})
