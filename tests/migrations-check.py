"""Cek guard migrasi: `python tests/migrations-check.py` (tanpa database, tanpa psycopg2).

Migrasi yang sudah diterapkan tidak boleh dijalankan ulang diam-diam setelah
filenya berubah; runner harus menolak semuanya kecuali file itu diizinkan
lewat ALLOW_MIGRATION_REAPPLY.
"""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("apply_migrations", os.path.join(ROOT, "scripts", "apply_migrations.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


entries = [("1_a.sql", "h1"), ("2_b.sql", "h2"), ("3_c.sql", "h3")]

actions, refused = mod.plan(entries, {"1_a.sql": "h1", "2_b.sql": "h2"}, set())
check("file baru diterapkan, file lama dilewati",
      not refused and [a[0] for a in actions] == ["skip", "skip", "apply"])

actions, refused = mod.plan(entries, {"1_a.sql": "OLD", "2_b.sql": "h2"}, set())
check("checksum berubah -> ditolak", refused == ["1_a.sql"])

actions, refused = mod.plan(entries, {"1_a.sql": "OLD", "2_b.sql": "h2"}, {"1_a.sql"})
check("checksum berubah + diizinkan -> update", not refused and actions[0][:2] == ("update", "1_a.sql"))

actions, refused = mod.plan(entries, {"1_a.sql": "OLD", "2_b.sql": "OLD"}, {"1_a.sql"})
check("izin hanya untuk file yang disebut", refused == ["2_b.sql"])

actions, refused = mod.plan(entries, {"1_a.sql": None}, set())
check("baris lama tanpa checksum -> baseline", actions[0][0] == "baseline" and not refused)

check("ALLOW_MIGRATION_REAPPLY dipisah koma",
      mod.allowed_reapply(" 1_a.sql, ,2_b.sql ") == {"1_a.sql", "2_b.sql"})
check("ALLOW_MIGRATION_REAPPLY kosong -> tidak ada izin", mod.allowed_reapply("") == set())

names = [os.path.basename(p) for p in mod.migration_files(os.path.join(ROOT, "migration"))]
nums = [int(n.split("_", 1)[0]) for n in names]
check("urutan file migrasi numerik", nums == sorted(nums))

if fails:
    print("GAGAL:", ", ".join(fails))
    sys.exit(1)
print("Semua pemeriksaan migrasi lolos.")
