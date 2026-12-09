"""Apply numbered SQL migrations once, in order, and detect edited migrations.

Usage:
    SUPABASE_DB_URL="postgresql://..." python scripts/apply_migrations.py

Behavior:
- new file                         -> apply and record version + checksum
- applied file, same checksum      -> skip
- applied file, checksum changed   -> REFUSE: nothing is applied, the job fails
- first run on old rows            -> baseline checksum without re-applying

Applied migrations are immutable. Re-running an old file can bring back
policies or grants that a later migration replaced, so put every change in a
new numbered file instead. To deliberately re-apply an edited file, set
ALLOW_MIGRATION_REAPPLY to its exact file name (comma-separate several), for
example ALLOW_MIGRATION_REAPPLY=17_log_visit_idempotent.sql.

The workflow .github/workflows/migrate.yml runs this automatically when a
migration file changes on main.
"""
import glob
import hashlib
import os
import re
import sys


def checksum(path):
    # Normalize line endings and a UTF-8 BOM so Windows/Linux produce the same hash.
    data = open(path, "rb").read().lstrip(b"\xef\xbb\xbf")
    data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return hashlib.sha256(data).hexdigest()


def migration_files(folder="migration"):
    files = glob.glob(os.path.join(folder, "*.sql"))
    files.sort(key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", os.path.basename(p))])
    return files


def allowed_reapply(value=None):
    value = os.environ.get("ALLOW_MIGRATION_REAPPLY", "") if value is None else value
    return {v.strip() for v in value.split(",") if v.strip()}


def plan(entries, recorded, allow):
    """entries: [(version, digest)]; recorded: {version: checksum or None}.

    Returns (actions, refused). actions: [(kind, version, digest)] with kind in
    apply/update/baseline/skip. refused: versions whose checksum changed and
    are not explicitly allowed. When refused is non-empty nothing may run.
    """
    actions, refused = [], []
    for version, digest in entries:
        if version not in recorded:
            actions.append(("apply", version, digest))
            continue
        old = recorded[version]
        if old is None:
            actions.append(("baseline", version, digest))
        elif old == digest:
            actions.append(("skip", version, digest))
        elif version in allow:
            actions.append(("update", version, digest))
        else:
            refused.append(version)
    return actions, refused


def main():
    url = os.environ.get("SUPABASE_DB_URL", "").strip()
    if not url:
        print("SUPABASE_DB_URL is not set. Add it as a GitHub Actions secret.")
        sys.exit(1)

    import psycopg2

    files = migration_files()
    by_version = {os.path.basename(p): p for p in files}
    entries = [(os.path.basename(p), checksum(p)) for p in files]

    conn = psycopg2.connect(url, connect_timeout=20)
    conn.autocommit = False
    cur = conn.cursor()

    cur.execute("""
    create table if not exists public.jm_migrations (
      version text primary key,
      applied_at timestamptz not null default now()
    )
    """)
    cur.execute("alter table public.jm_migrations add column if not exists checksum text")
    conn.commit()

    cur.execute("select version, checksum from public.jm_migrations")
    recorded = dict(cur.fetchall())

    actions, refused = plan(entries, recorded, allowed_reapply())
    if refused:
        for version in refused:
            print(f"REFUSED  {version}: already applied, but the file changed since then.")
        print("Applied migrations must not be edited. Revert the change and put it in a new")
        print("numbered migration, or set ALLOW_MIGRATION_REAPPLY=<file name> to re-apply on purpose.")
        print("Nothing was applied.")
        conn.close()
        sys.exit(1)

    applied = updated = skipped = 0
    for kind, version, digest in actions:
        if kind == "skip":
            print(f"skip     {version} ({digest[:8]})")
            skipped += 1
            continue
        if kind == "baseline":
            cur.execute("update public.jm_migrations set checksum=%s where version=%s", (digest, version))
            conn.commit()
            print(f"baseline {version} ({digest[:8]})")
            skipped += 1
            continue

        sql = open(by_version[version], encoding="utf-8-sig").read()
        label = "apply   " if kind == "apply" else "UPDATE  "
        print(f"{label} {version} ({digest[:8]})")
        try:
            cur.execute(sql)
            if kind == "apply":
                cur.execute("insert into public.jm_migrations(version, checksum) values (%s, %s)", (version, digest))
                applied += 1
            else:
                cur.execute("update public.jm_migrations set checksum=%s, applied_at=now() where version=%s", (digest, version))
                updated += 1
            conn.commit()
        except Exception as exc:
            conn.rollback()
            print(f"FAILED   {version}: {exc}")
            sys.exit(1)

    conn.close()
    print(f"done: {applied} applied, {updated} updated, {skipped} skipped, {len(files)} total")


if __name__ == "__main__":
    main()
