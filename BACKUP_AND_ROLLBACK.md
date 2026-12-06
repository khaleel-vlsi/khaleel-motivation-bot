# BACKUP & ROLLBACK GUIDE — `khaleel-motivation-bot`

## 1. Backup Branch
- Verified working baseline is saved on branch: `backup-phase2a-stable`.

## 2. Database Safety
- Never delete rows or drop tables in `analytics_history.db`. All schema updates must be append-only (`ALTER TABLE` or `CREATE TABLE IF NOT EXISTS`).

## 3. How to Roll Back Immediately If Needed
- On GitHub: Open any broken commit in `khaleel-motivation-bot` > click **Revert** > **Create pull request** > **Merge pull request**.
