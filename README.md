# Jetro Knowledge Hub

Internal learning platform built from the Kejasamargaan training notes. The
repository contains only the public application shell. **Learning content lives
in Supabase and is protected by Supabase Auth + Row Level Security (RLS).**

## Architecture

- `index.html` is built from `template.html`, `app.css`, and `app.js`. It contains
  the login screen and the app shell, but **no learning content**.
- `jh.html` is the Jetro Hub scaffold. It uses the same Supabase Auth session as
  the Knowledge Hub.
- Supabase stores the shared knowledge row in `public.hub_state` and the quiz
  bank in the quiz tables. Direct table access is revoked; data is reached
  through RLS-protected tables and scoped RPCs.
- The browser only uses the **publishable/anon key**. The `service_role` key is
  never shipped to the browser.
- GitHub Pages serves only `index.html`, `jh.html`, `robots.txt`, and `assets/`.
  The HTML is public by nature; the data is not.

## Access model

| Role | Capabilities |
| --- | --- |
| `owner` | Everything, including appointing admins. Cannot be edited by admins. |
| `admin` | Approve/reject signups, manage maintainer/viewer roles, analytics, content, quiz. |
| `maintainer` | Read and edit content/quiz. |
| `viewer` | Read material and take quizzes. No edits. |

New signups are **pending** by default. Pending and rejected accounts can log in
but cannot read any hub data: `can_access_hub()` returns false, RLS blocks the
row, and every quiz/analytics RPC starts with `assert_hub_member()` or
`assert_hub_editor()`.

The owner account is `pepsimanps4@gmail.com` (change it in
`migration/13_roles_signup.sql` if needed).

## Admin app (`admin.html`)

Admin functions live in a separate app, not inside every menu. It is the
**Admin** card in the app picker and uses the same `jmhub.auth` Supabase session
as the Knowledge Hub.

Tabs:

- **Ringkasan** — active users now and visit totals.
- **Pengguna** — approve/reject, roles, activate/deactivate, send password
  reset, and **Tambah akun** (name/email/temporary password/role).
- **Modul berubah** — recent content edits with editor name.
- **Analitik** — account, name, role, page, device, and masked IP history.
- **Data** — export a JSON backup.

Only `owner`/`admin` can open it; maintainers keep contextual edit controls in
the Knowledge Hub, and viewers have neither. `admin.html` is statically public
like every GitHub Pages file, but every RPC and RLS policy re-checks the role
server-side. The main Knowledge Hub nav no longer carries the old `Data &
pengaturan` and `Kelola pengguna` menus.

## Public signup and approval

1. A user opens the site and clicks **Daftar akun**.
2. Supabase Auth creates the account. The `handle_new_user()` trigger inserts a
   `public.profiles` row with `role='viewer'`, `status='pending'`.
3. The user confirms their email if email confirmation is enabled, then logs in.
   They see **Menunggu persetujuan**.
4. An owner/admin opens **Kelola pengguna** (`#/users`), approves or rejects the
   account, and sets the role.
5. Approval flips `profiles.status` to `approved`; the next request passes RLS.

### Creating the owner / first admin

The owner account must exist in Supabase Auth. Either:

- **Dashboard:** Authentication → Users → Add user. Use
  `pepsimanps4@gmail.com`, set a strong password, and enable auto-confirm.
  The trigger makes that email `owner/approved`.
- **Local script:** `node scripts/create_admin.mjs` with
  `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` set in the environment. The
  password is typed locally and is never written to disk. The service-role key
  is used only by this local script, never by the website.

### Signup confirmation and admin-created accounts

- Keep **email signup enabled**; the approval gate is `profiles.status='pending'`.
- Keep **Confirm email** on in Supabase → Authentication → Sign In / Providers →
  Email. Approval is only meaningful when the address is proven to belong to
  the person who signed up; without confirmation anyone can register any
  address.
- New users confirm their email first, then see the pending screen until an
  admin approves them. Supabase's built-in mailer has strict rate limits;
  configure custom SMTP for volume.
- **Admin add account:** open the **Kelola pengguna** page and use
  **Tambah akun baru di Supabase Auth**. Creating Auth users requires the
  service-role/Admin API, so it must happen in the Supabase dashboard (or a
  server-side Edge Function), never in the static browser app. Add the user,
  then approve/set their role on the same admin page.

### Profile, lock, and live users

- Users edit **Nama lengkap**, **Nama panggilan**, and **Bidang** from the
  account dialog (top-right name). The name is shown in the top bar, the app
  picker, and the admin list.
- The **🔒 Kunci** button locks the tab and clears rendered content; reopening
  requires the account password. The separate **⎋ Keluar** button logs out and
  clears the Supabase session.
- Admins see **Aktif sekarang** and **Riwayat kunjungan** with the account,
  name, nickname, role, path, and masked IP. This is admin-only via
  `get_hub_live_users()` / `get_hub_recent_users()`.

### Password reset

The login screen has **Lupa password?**. It calls Supabase's recovery endpoint
and the reset link returns to the current origin; the app detects
`type=recovery` and opens the change-password dialog. Add both
`https://jetro.site/` and `https://mobs3288.github.io/jm-knowledge-hub/` to
Supabase Authentication → URL Configuration → Redirect URLs (and set the Site URL
to the domain you actually use) or the link falls back to localhost. Signup
confirmation emails use the same Site URL.

## Setup

1. Create a Supabase project.
2. Run the SQL migrations in order: `migration/1_schema.sql` through the
   highest-numbered file. The included `.github/workflows/migrate.yml` applies
   new files on `main` when the `SUPABASE_DB_URL` secret is configured.
   Applied migrations are immutable: if an applied file changes, the job stops
   without applying anything. Put changes in a new numbered file. To re-apply
   an edited file on purpose, set the repository variable
   `ALLOW_MIGRATION_REAPPLY` to its file name for that run, then clear it.
3. Set the GitHub repository variables `SUPABASE_URL` and
   `SUPABASE_ANON_KEY` (publishable key only).
4. Create the owner account (see above).
5. Deploy. The build fails closed if the Supabase variables are missing, so
   content cannot be embedded in the public HTML by accident.

The quiz bank and knowledge content were migrated into Supabase. There are no
`knowledge.json`, `data.js`, or `sources/` files in the repository; keep local
backups outside Git.

## Editing content

- `owner`, `admin`, and `maintainer` accounts can turn on **Mode edit** and edit
  sessions, topics, blocks, cheat sheets, paths, and the quiz bank.
- `viewer` accounts do not see edit controls and the action handlers reject
  edits even if called manually.
- Writes go to `public.hub_state` through PostgREST with the user's JWT; RLS
  requires an approved profile.
- Local data is kept in memory only. Reloading the page requires a valid session
  and fetches fresh data. Use **Export JSON** for backups.
- The Data page (`#/data`) is admin-only and shows masked analytics.

## Security rules

- **Never** put the `service_role`/secret key in the frontend, `index.html`,
  `app.js`, Git, or a screenshot. It bypasses RLS.
- Only the publishable/anon key may be embedded in the static shell.
- RLS must stay enabled on `hub_state`, `profiles`, `devices`, `hub_visits`,
  `hub_presence`, `jm_flags`, and the quiz tables.
- `verify_quiz_certificate` is the only intentionally public RPC (QR
  verification). It returns masked NK and no sensitive internal fields.
- Public HTML cannot be made secret on GitHub Pages. `robots.txt` and the
  `noindex` meta tag discourage search engines, but a determined person can still
  fetch the HTML. Confidential data is protected by RLS, not by hiding the file.
- **Direct API calls:** a static SPA cannot prevent someone from calling the
  Supabase URL directly. What it *can* do, and does, is make the anonymous key
  useless for data: RLS returns 401/0 rows, pending accounts are blocked by
  `can_access_hub()`, viewers cannot write, and quiz/analytics RPCs start with
  `assert_hub_member()`/`assert_hub_editor()`. An **approved** user can still
  call APIs that their role allows; that is inherent to a browser app. To stop
  even that, you would need a server-side proxy/BFF and rate limiting, which is a
  different architecture.
- Search engines may already have cached the old public site. After deploying,
  use Google Search Console → Removals if you need to request removal.
- Revoke access by setting `profiles.active=false` or deleting the Auth user.
  `can_access_hub()` checks `active`.
- The owner can appoint admins. Admins cannot modify owners or other admins, and
  nobody can change their own role/status through the UI.

## Repo structure

```
KnowledgeHub/
├─ index.html              generated public shell (gitignored)
├─ template.html           HTML shell
├─ app.css / app.js        UI and application logic
├─ build.py                shell builder (fails without Supabase config)
├─ jh.html                 Jetro Hub shell + shared Supabase session
├─ admin.html / admin.css / admin.js   separate Admin app (owner/admin only)
├─ robots.txt              disallow indexing
├─ assets/                 logo and QR helper
├─ migration/              1..18 SQL migrations (append-only)
├─ scripts/
│  ├─ apply_migrations.py  applies new SQL once; refuses edited applied files
│  └─ create_admin.mjs     local owner-account creator (service key stays local)
├─ tests/                  dependency-free checks
└─ .github/workflows/      pages.yml, migrate.yml
```

## Threat model notes

Protected: knowledge content, quiz bank/answer keys, participant results,
certificates (except public QR verification), analytics, user list, and role
changes.

Not protected: the fact that the site exists, the application JavaScript, the
logo, and the login/registration UI. GitHub Pages always serves these publicly.

If you need the **page itself** hidden (not just the data), put the site behind
an identity-aware proxy such as Cloudflare Access, or host it on a platform with
built-in SSO. The Supabase login gate remains mandatory in every case.
