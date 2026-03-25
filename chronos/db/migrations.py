"""
Database migrations for Chronos tables.

Run these in the Supabase SQL editor to create required tables.
"""

MIGRATIONS = """
-- ============================================================================
-- Chronos Database Schema
-- Run this in Supabase SQL Editor
-- ============================================================================

-- Raw article storage
CREATE TABLE IF NOT EXISTS raw_articles (
    id SERIAL PRIMARY KEY,
    url_hash VARCHAR(64) UNIQUE,
    url TEXT,
    title TEXT,
    summary TEXT,
    source VARCHAR(128),
    region VARCHAR(32),
    published_at TIMESTAMPTZ,
    fetched_at TIMESTAMPTZ DEFAULT NOW(),
    tier1_score REAL,
    processed BOOLEAN DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS idx_raw_articles_region ON raw_articles(region);
CREATE INDEX IF NOT EXISTS idx_raw_articles_fetched ON raw_articles(fetched_at DESC);
CREATE INDEX IF NOT EXISTS idx_raw_articles_processed ON raw_articles(processed);

-- Event clusters
CREATE TABLE IF NOT EXISTS event_clusters (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    first_seen TIMESTAMPTZ,
    headline TEXT,
    source_count INTEGER,
    regions TEXT[],
    convergence_score REAL,
    entities TEXT[],
    escalated BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_clusters_escalated ON event_clusters(escalated);
CREATE INDEX IF NOT EXISTS idx_clusters_first_seen ON event_clusters(first_seen DESC);

-- Signal classifications
CREATE TABLE IF NOT EXISTS signal_classifications (
    id SERIAL PRIMARY KEY,
    cluster_id UUID REFERENCES event_clusters(id),
    event_type VARCHAR(32),
    outcome_status VARCHAR(32),
    confidence REAL,
    key_entities TEXT[],
    binary_outcome VARCHAR(8),
    temporal_urgency VARCHAR(16),
    market_ticker VARCHAR(128),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_signals_cluster ON signal_classifications(cluster_id);
CREATE INDEX IF NOT EXISTS idx_signals_created ON signal_classifications(created_at DESC);

-- Portfolio snapshots
CREATE TABLE IF NOT EXISTS portfolio_snapshots (
    id SERIAL PRIMARY KEY,
    portfolio_value REAL,
    phase VARCHAR(16),
    open_positions INTEGER,
    daily_pnl REAL,
    snapshot_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_snapshots_time ON portfolio_snapshots(snapshot_at DESC);

-- Phase transitions
CREATE TABLE IF NOT EXISTS phase_transitions (
    id SERIAL PRIMARY KEY,
    from_phase VARCHAR(16),
    to_phase VARCHAR(16),
    bankroll REAL,
    reason TEXT,
    transitioned_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_transitions_time ON phase_transitions(transitioned_at DESC);

-- ============================================================================
-- Row Level Security (RLS) - Enable for production
-- ============================================================================

-- Enable RLS on all tables
ALTER TABLE raw_articles ENABLE ROW LEVEL SECURITY;
ALTER TABLE event_clusters ENABLE ROW LEVEL SECURITY;
ALTER TABLE signal_classifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE portfolio_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE phase_transitions ENABLE ROW LEVEL SECURITY;

-- Allow authenticated users full access (adjust for your security model)
CREATE POLICY "Allow all for authenticated" ON raw_articles
    FOR ALL USING (true);

CREATE POLICY "Allow all for authenticated" ON event_clusters
    FOR ALL USING (true);

CREATE POLICY "Allow all for authenticated" ON signal_classifications
    FOR ALL USING (true);

CREATE POLICY "Allow all for authenticated" ON portfolio_snapshots
    FOR ALL USING (true);

CREATE POLICY "Allow all for authenticated" ON phase_transitions
    FOR ALL USING (true);
"""


def print_migrations():
    """Print migrations for manual execution."""
    print(MIGRATIONS)


if __name__ == "__main__":
    print_migrations()
