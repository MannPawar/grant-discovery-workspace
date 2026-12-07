# Supabase setup

Without this, the app still searches and still drafts. What it loses is
everything that persists: the Grant Cache tab stays empty, bookmarks vanish on
refresh, and stored grants never merge into later runs. The app says so in the
per-run search audit rather than failing, which is easy to miss.

Budget about ten minutes, most of it waiting for the project to provision.

---

## 1. Create the project

1. Go to [supabase.com](https://supabase.com) and sign in.
2. **New project**. Pick any name.
3. It asks for a **database password**. You will not need it for this app, which
   authenticates with an API key instead. Save it in your password manager
   anyway, because it cannot be retrieved later.
4. Choose the region closest to you and create.

Provisioning takes a minute or two. Wait for the project dashboard to load
before continuing.

## 2. Create the table

1. Open **SQL Editor** in the left sidebar, then **New query**.
2. Paste the entire contents of [schema.sql](schema.sql).
3. **Run**.

You should see "Success. No rows returned." The script is idempotent, so
re-running it is safe.

That file creates the table, three indexes, and the row-level security policies.
The policies matter more than they look: see the note in step 5.

## 3. Copy the two credentials

1. **Project Settings** (the gear icon), then **API**.
2. Copy the **Project URL**. It looks like `https://abcdefghijkl.supabase.co`.
3. Copy the **anon / public** key. Depending on how new your project is this is
   either a long JWT starting `eyJ...` or a key starting `sb_publishable_...`.
   Either works.

Do **not** use the `service_role` key. It bypasses row-level security entirely,
and this app ships its key to the browser session.

## 4. Put them in the secrets file

Create `.streamlit/secrets.toml` from the template:

```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```

Then open it and replace both placeholder values:

```toml
SUPABASE_URL = "https://abcdefghijkl.supabase.co"
SUPABASE_KEY = "eyJhbGciOi..."
```

Both values must be quoted. `SUPABASE_URL` is the project origin only, with no
trailing slash and no `/rest/v1` path; the app appends that itself.

`secrets.toml` is already in `.gitignore`. Keep it that way.

## 5. Verify before trusting the UI

```bash
python scripts/verify_supabase.py
```

It checks the file parses, the project answers, the key is accepted, the table
exists, and that a row can be written *and read back*, then deletes its probe
row. It prints no key material. Deleting the probe needs the probe-only DELETE
policy at the end of `schema.sql`; if your table was set up before that policy
existed, re-run `schema.sql`. The app never shows probe rows either way.

That read-back step is the one worth having. The most common broken state is RLS
enabled with an INSERT policy but no SELECT policy: writes appear to succeed,
reads come back empty, and the app reports an empty cache rather than an error.
The script names that case specifically.

## 6. Restart Streamlit

Streamlit reads secrets at startup, so a running app will not pick up the new
file. Stop it and start it again:

```bash
streamlit run app.py
```

Confirm it worked: run a search, then open the **Grant Cache** tab. It should
list what the run just found. The audit panel should no longer say
"Cache unavailable for upsert".

---

## For the deployed app

Streamlit Community Cloud does not read `secrets.toml` from the repository, and
it must not: the file is gitignored precisely so the key never lands in Git.
Add the same two keys under the app's **Advanced settings, Secrets**, in the same
TOML format, then reboot the app.

## Before the symposium

**Free projects pause after seven days without activity.** A paused project
refuses connections, so the cache and bookmarks tabs go dead exactly the way an
unconfigured install does. Resuming takes one click in the dashboard but a minute
or two to come back.

Open the dashboard the morning of the demo, resume it if it has paused, and run
`python scripts/verify_supabase.py` once before you present.

## What is actually stored

Grant metadata scraped from public funder pages: title, source, summary,
deadline, funding amount, eligibility, the score and its breakdown, and the
bookmark flag.

Uploaded documents are never written here. They are held in memory for the
session, which is what the privacy claim in the paper rests on. The RLS policies
in `schema.sql` give the anon role read and write access to this one table and
nothing else.
