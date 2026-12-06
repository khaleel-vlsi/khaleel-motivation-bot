# IMPLEMENTATION ROADMAP — `khaleel-motivation-bot`
**Rule:** Never break existing working files (`bot.py`, `media.py`, `render.py`, `upload.py`, `analytics.py`, `report.py`, `competitor_radar.py`).

## Phase 1: Repository Audit & Safety Backup (Today — Dec 7, 2026)
- Create `backup-phase2a-stable` branch.
- Commit `PROJECT_AUDIT.md`, `IMPLEMENTATION_ROADMAP.md`, and `BACKUP_AND_ROLLBACK.md`.

## Phase 2: Retention & Bottleneck Diagnosis Engine (`retention_engine.py`)
- Query `analytics_history.db` using age-matched cohorts (`24h`, `7d`, `28d`, `lifetime`) separately across `short`, `long`, and `documentary`.
- Pull traffic sources, returning viewers, and retention drop-off curves where available.
- Generate `RETENTION_DIAGNOSIS.md` answering all 10 growth bottleneck questions with real numbers (and flagging `INSUFFICIENT DATA` where fewer than 5 videos exist).

## Phase 3: Multi-Candidate Hook Engine (`hook_engine.py`)
- Generate 5 candidate Telugu hooks per script, score each 0–100 across 8 criteria, reject clichés/misleading hooks, and enforce a quality threshold (`>= 78/100`).

## Phase 4: Script Originality & Fact-Trace Engine (`originality_check.py`)
- Check every new script against the last 100 scripts for repeated hooks, repeated sentences, duplicate biographies, and generic AI language before rendering.

## Phase 5: Statistical Duration Guardrails & Conversion Boosters
- Require `>= 8` age-matched Shorts per duration bucket before weighting traffic.
- Auto-sort uploads into pillar playlists and post an initial Telugu engagement comment in `upload.py`.
