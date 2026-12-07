-- Run once in the Supabase SQL editor before first use.
-- Safe to re-run: every statement is idempotent.

CREATE TABLE IF NOT EXISTS grant_opportunities (
  id TEXT PRIMARY KEY,
  title TEXT,
  source_name TEXT,
  source_url TEXT,
  search_url TEXT,
  summary TEXT,
  deadline TEXT DEFAULT 'Unknown',
  funding_amount TEXT DEFAULT 'Unknown',
  eligibility TEXT DEFAULT 'Unknown',
  location TEXT DEFAULT 'Unspecified',
  status TEXT DEFAULT 'Unknown',
  opportunity_id TEXT DEFAULT '',
  raw_text TEXT DEFAULT '',
  ranking_notes JSONB DEFAULT '[]',
  scoring_breakdown JSONB DEFAULT '{}',
  total_score FLOAT DEFAULT 0.0,
  is_bookmarked BOOLEAN DEFAULT FALSE,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- The merge query orders by discovery time and filters on status; the browse
-- and bookmark views order by score. Without these, both scan the whole table.
CREATE INDEX IF NOT EXISTS grant_opportunities_created_at_idx
  ON grant_opportunities (created_at DESC);
CREATE INDEX IF NOT EXISTS grant_opportunities_total_score_idx
  ON grant_opportunities (total_score DESC);
CREATE INDEX IF NOT EXISTS grant_opportunities_bookmarked_idx
  ON grant_opportunities (is_bookmarked) WHERE is_bookmarked;

-- ---------------------------------------------------------------------------
-- Row Level Security
-- ---------------------------------------------------------------------------
-- The app authenticates with the anon key only: there are no user accounts, and
-- both reads and writes come from that one role. With RLS on and no policies,
-- every request returns an empty list and every write is silently dropped, which
-- looks exactly like "the cache is empty" rather than like an error. The
-- policies below let the anon role read, insert and update this one table, and
-- delete only the verifier's probe rows.
--
-- What that exposes: grant metadata scraped from public funder pages. Uploaded
-- documents are never written here. They are held in memory for the session,
-- which is what the privacy claim rests on.
--
-- If you would rather not expose it at all, skip this block, disable RLS on the
-- table, and keep the anon key out of any public repository.

ALTER TABLE grant_opportunities ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS anon_read_grants ON grant_opportunities;
CREATE POLICY anon_read_grants
  ON grant_opportunities FOR SELECT
  TO anon USING (true);

DROP POLICY IF EXISTS anon_insert_grants ON grant_opportunities;
CREATE POLICY anon_insert_grants
  ON grant_opportunities FOR INSERT
  TO anon WITH CHECK (true);

-- Upserts arrive as INSERT ... ON CONFLICT DO UPDATE, so the merge-duplicates
-- write path needs UPDATE as well as INSERT. Bookmarking is an update too.
DROP POLICY IF EXISTS anon_update_grants ON grant_opportunities;
CREATE POLICY anon_update_grants
  ON grant_opportunities FOR UPDATE
  TO anon USING (true) WITH CHECK (true);

-- scripts/verify_supabase.py writes one probe row to prove writes work, then
-- deletes it. This lets the anon role delete those probe rows and nothing else.
DROP POLICY IF EXISTS anon_delete_verify_probe ON grant_opportunities;
CREATE POLICY anon_delete_verify_probe
  ON grant_opportunities FOR DELETE
  TO anon USING (starts_with(id, '__verify__'));