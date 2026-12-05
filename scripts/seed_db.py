"""Create or reset the SQLite database (data/store.db) with the synthetic catalogue, stock and sample history."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from server import db

db.reset()
c = db.conn()
for t in ("locations", "products", "stock", "lost_sales"):
    print(t, c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
print("database ready at", db._path())
