# Deploying Grant Central Station to a public URL

Goal: a link anyone can open, with nothing to install and no account to create.

The app is a stock Streamlit application with pinned dependencies, so the
hosting itself is straightforward. The one real decision is which model serves a
hosted instance, because **a deployed app cannot reach an Ollama running on your
laptop**.

---

## The model decision

Locally the app talks to Ollama, so no data leaves the machine. That is what the
privacy claim rests on, and it stays true for anyone who clones the repo.

A hosted instance has three options:

| Option | Visitor experience | Cost | Privacy |
|---|---|---|---|
| **A. Operator supplies an OpenRouter key** | Works immediately, nothing to configure | Free on a free-tier model | Prompts go to OpenRouter |
| **B. Visitor supplies their own key** | Must have an API account | Free to you | Visitor's own provider |
| **C. Tunnel to a local Ollama** | Works only while your machine is up | Free | Stays on your machine |

**Option A is what makes "no installation required of the end user" true**, and
the app now supports it: if a provider's key is present in the host's secrets,
the sidebar uses it automatically, preselects that provider when Ollama is
unreachable, and says "Using the key configured for this deployment."

Option C is the honest demo of the privacy story, and the app supports it
already: run Ollama locally, expose it with a tunnel, and paste the tunnel URL
into the Ollama Base URL field. The `ngrok-skip-browser-warning` header is
already sent. Good for a live demo, fragile for a link in a paper.

You can do both: deploy with Option A so the link always works, and switch the
base URL to a tunnel during the demo to show local operation.

---

## Steps

### 1. Make the repository public

Streamlit can deploy a private repo, but the paper also claims the code "may be
easily forked," and an artifact citation needs a reachable URL. Public serves
all three.

Check first that no secrets were ever committed:

```bash
git log --all --full-history -- .streamlit/secrets.toml
```

That should print nothing. `.streamlit/secrets.toml` is gitignored, and the
corpus directories are too.

### 2. Get a free OpenRouter key

Sign up at [openrouter.ai](https://openrouter.ai) and create an API key. The
configured default model is `particle-ai/particle-1:free`, so a public instance
costs nothing to run. It was chosen by running four free models through the real
extraction pipeline on the same live sources: it found as many grants, deadlines
and amounts as the others and was 3 to 7 times faster.

Two limits to plan around:

- **Free-tier accounts get 50 free-model requests a day,** across all users of
  the deployment. One search plus a draft uses about 28, so a free account
  supports roughly one full run a day. OpenRouter raises the daily limit for
  accounts that have bought credit; check its current terms.
- **Some free models are not available to this app.** The free variant of
  Inkling 2 Small, for example, is served only to agent tools on OpenRouter's
  approved list and returns 403 otherwise. Test a model with your key before
  making it the default.

### 3. Set up Supabase

Follow [SUPABASE_SETUP.md](SUPABASE_SETUP.md), then confirm with:

```bash
python scripts/verify_supabase.py
```

Without it the app still searches and drafts, but the Grant Cache and Bookmarks
tabs stay empty, and the paper names the Supabase backend explicitly.

### 4. Deploy

1. Go to [share.streamlit.io](https://share.streamlit.io) and sign in with GitHub.
2. **New app**, pick `MannPawar/grant-discovery-workspace`, branch `main`, main
   file `app.py`.
3. Open **Advanced settings** and select **Python 3.13**. The suite is verified
   on 3.13 and 3.14. If 3.13 is not offered, 3.12 will very likely work but is
   untested.
4. Still in Advanced settings, paste into **Secrets**:

```toml
SUPABASE_URL = "https://YOUR-PROJECT-REF.supabase.co"
SUPABASE_KEY = "your-anon-or-publishable-key"
OPENROUTER_API_KEY = "sk-or-v1-..."
```

   `SUPABASE_URL` is the project address only, without `/rest/v1`.

5. Deploy. First build takes a few minutes while dependencies install.
6. Apps from a private repository start private. To let anyone open it: **Share**
   (top right of the app), then set who can view it to public.

### 5. Check the deployed instance

- The sidebar preselects **OpenRouter** and shows "Using the key configured for
  this deployment."
- No red warning about reaching Ollama.
- A search returns ranked grants.
- **Grant Cache** lists what the run found, which proves Supabase is wired up.
- Opening the Proposal Workspace without uploading anything shows the refusal
  notice, not a fabricated draft. That is correct behaviour.
- Upload a PDF under **Private source docs**, then draft. Uploaded documents are
  held in memory for the session and never written to the database.

---

## Keeping the link alive

**Streamlit Community Cloud sleeps apps after inactivity.** A sleeping app shows
a "wake up" button and takes about thirty seconds to come back. That is normally
fine, but open the link yourself before anyone follows it from the paper.

**Free Supabase projects pause after seven days idle.** A paused project makes
the cache and bookmark tabs go dead exactly as an unconfigured install does.
Resume it from the dashboard and re-run the verifier before presenting.

Do both the morning of the symposium.
