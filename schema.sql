-- Run once in the Supabase SQL editor before first use.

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
