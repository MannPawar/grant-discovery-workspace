"""Check that Supabase is wired up correctly, before trusting the app's UI.

Reads .streamlit/secrets.toml directly rather than through st.secrets, so it can
run outside a Streamlit session. Exercises the same PostgREST calls the app makes
and reports the first thing that fails, with the fix.

    python scripts/verify_supabase.py

Prints no key material.
"""
from __future__ import annotations

import pathlib
import sys
import tomllib
import uuid

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
SECRETS = ROOT / ".streamlit" / "secrets.toml"
TABLE = "grant_opportunities"
OK, BAD = "  PASS", "  FAIL"


def die(step: str, problem: str, fix: str) -> None:
    print(f"{BAD}  {step}")
    print(f"\n  Problem: {problem}")
    print(f"  Fix:     {fix}\n")
    sys.exit(1)


print("\nSupabase check\n" + "-" * 60)

# 1. Secrets file -----------------------------------------------------------
if not SECRETS.exists():
    die(
        "secrets file",
        f"{SECRETS} does not exist.",
        "Copy .streamlit/secrets.toml.example to .streamlit/secrets.toml and "
        "fill in the two values.",
    )

if SECRETS.read_bytes().startswith(b"\xef\xbb\xbf"):
    die("secrets file",
        "The file starts with an invisible byte-order mark (BOM). Windows Notepad "
        "and PowerShell add one, and TOML parsers then reject the first line.",
        "In Notepad: File, Save As, set Encoding to 'UTF-8' (not 'UTF-8 with BOM'), "
        "save over the same file.")

try:
    conf = tomllib.loads(SECRETS.read_text(encoding="utf-8"))
except tomllib.TOMLDecodeError as exc:
    die("secrets file", f"{SECRETS} is not valid TOML: {exc}",
        'Both values must be quoted, e.g. SUPABASE_URL = "https://abc.supabase.co"')

url = str(conf.get("SUPABASE_URL", "")).rstrip("/")
key = str(conf.get("SUPABASE_KEY", ""))

if not url or "YOUR-PROJECT-REF" in url:
    die("SUPABASE_URL", "Missing, or still the placeholder.",
        "Supabase dashboard, Project Settings, API, copy the Project URL.")
if not key or key == "your-anon-key-here":
    die("SUPABASE_KEY", "Missing, or still the placeholder.",
        "Supabase dashboard, Project Settings, API, copy the anon / public key.")
if not url.startswith("https://"):
    die("SUPABASE_URL", f"Does not start with https:// (got {url[:30]!r}).",
        "Use the full Project URL, e.g. https://abcdefgh.supabase.co")
if url.endswith("/rest/v1"):
    die("SUPABASE_URL", "Includes the /rest/v1 path.",
        "Store only the project origin; the app appends /rest/v1 itself.")

print(f"{OK}  secrets file parsed")
print(f"        project: {url}")
print(f"        key:     {key[:6]}...{key[-4:]} ({len(key)} chars)")

rest = f"{url}/rest/v1"
headers = {
    "apikey": key,
    "Authorization": f"Bearer {key}",
    "Content-Type": "application/json",
}

# 2. Reachability and key, checked against the table the app uses ------------
# Not against the API root: Supabase now serves /rest/v1/ only to secret keys,
# so a valid publishable or anon key gets 401 there ("Secret API key
# required") even though every call the app makes succeeds. The app never
# touches the root, so neither does this check.
try:
    r = requests.get(f"{rest}/{TABLE}", headers=headers, params={"select": "id", "limit": "1"}, timeout=20)
except requests.exceptions.RequestException as exc:
    die("connection", f"Could not reach {rest}: {exc}",
        "Check the project URL and that the project is not paused. Free "
        "projects pause after a week idle; resume it from the dashboard.")

if r.status_code in (401, 403):
    die("authentication", f"PostgREST rejected the key ({r.status_code}): {r.text[:160]}",
        "The key is wrong or belongs to another project. Copy the anon / "
        "publishable key from THIS project's API settings, not the secret key.")
print(f"{OK}  project reachable and key accepted")

# 3. Table exists -----------------------------------------------------------
if r.status_code == 404 or (r.status_code == 400 and "does not exist" in r.text):
    die("table", f"Table {TABLE!r} not found.",
        "Open the Supabase SQL editor, paste the contents of schema.sql, Run.")
if r.status_code != 200:
    die("table", f"Select failed {r.status_code}: {r.text[:200]}",
        "Run schema.sql in the SQL editor, including the RLS policy block.")
print(f"{OK}  table {TABLE!r} exists and is selectable")

# 4. Write, read back, clean up --------------------------------------------
probe = f"__verify__{uuid.uuid4().hex[:12]}"
row = {"id": probe, "title": "verification probe", "source_name": "verify_supabase.py",
       "total_score": 0.0, "is_bookmarked": False}

r = requests.post(f"{rest}/{TABLE}", headers={**headers,
                  "Prefer": "resolution=merge-duplicates,return=minimal"},
                  json=row, timeout=20)
if r.status_code in (401, 403) or (r.status_code == 200 and not r.text):
    pass
if r.status_code not in (200, 201, 204):
    hint = ("RLS is on with no INSERT policy for the anon role. Re-run the RLS "
            "block at the bottom of schema.sql."
            if r.status_code in (401, 403) else
            f"PostgREST said: {r.text[:200]}")
    die("write", f"Insert rejected ({r.status_code}).", hint)
print(f"{OK}  insert accepted")

r = requests.get(f"{rest}/{TABLE}", headers=headers,
                 params={"select": "*", "id": f"eq.{probe}"}, timeout=20)
rows = r.json() if r.status_code == 200 else []
if not rows:
    die("read-back", "The row was written but cannot be read back.",
        "RLS is on with an INSERT policy but no SELECT policy. This is the "
        "case that looks like 'the cache is empty' in the app. Re-run the RLS "
        "block at the bottom of schema.sql.")
print(f"{OK}  read-back returned the row")

requests.delete(f"{rest}/{TABLE}", headers=headers, params={"id": f"eq.{probe}"}, timeout=20)
left = requests.get(f"{rest}/{TABLE}", headers=headers,
                    params={"select": "id", "id": f"eq.{probe}"}, timeout=20)
if left.status_code == 200 and left.json():
    print("  NOTE  probe row could not be deleted: re-run schema.sql to add the")
    print("        probe-only DELETE policy. The app already hides probe rows.")
    print(f"        To remove it now: delete from {TABLE} where id = '{probe}';")
else:
    print(f"{OK}  probe row cleaned up")

# 5. What is actually stored ------------------------------------------------
r = requests.get(f"{rest}/{TABLE}", headers={**headers, "Prefer": "count=exact"},
                 params={"select": "id", "limit": "1"}, timeout=20)
total = r.headers.get("Content-Range", "").split("/")[-1]
print(f"\n  Rows currently stored: {total if total not in ('', '*') else 'unknown'}")
print("\n  Supabase is configured correctly. Restart Streamlit to pick it up.\n")
