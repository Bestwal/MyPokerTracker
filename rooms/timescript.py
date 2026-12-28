import sqlite3
from config import DB_PATH
from rooms.ggpoker import parse_ggpoker_hand

conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row

bad = conn.execute("SELECT id, raw FROM hands WHERE sb <= 0 OR bb <= 0 OR sb >= bb OR (bb / sb) > 3.01").fetchall()
print("Найдено кривых записей:", len(bad))

fixed = deleted = 0
for row in bad:
    parsed = parse_ggpoker_hand(row["raw"], calculate_ev=False)
    if parsed:
        conn.execute(
            "UPDATE hands SET sb=?, bb=?, net=?, rake=? WHERE id=?",
            (parsed["sb"], parsed["bb"], parsed["net"], parsed["rake"], row["id"])
        )
        fixed += 1
    else:
        conn.execute("DELETE FROM hands WHERE id=?", (row["id"],))
        deleted += 1

conn.commit()
print(f"Исправлено: {fixed}, удалено битых: {deleted}")
