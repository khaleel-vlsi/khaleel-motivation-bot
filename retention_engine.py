import os, json, time, sqlite3
from datetime import datetime, timedelta, timezone
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

print("1. Starting Retention & Bottleneck Diagnosis Engine...", flush=True)

DB_PATH = "analytics_history.db"
REPORT_PATH = "RETENTION_DIAGNOSIS.md"

conn = sqlite3.connect(DB_PATH)
c = conn.cursor()

# Append-only schema extension (never drops or deletes existing snapshots)
for col_def in [
    "traffic_sources_json TEXT",
    "returning_viewers INTEGER",
    "new_viewers INTEGER",
    "engaged_views INTEGER",
    "retention_drop_point TEXT",
    "diagnosis_label TEXT"
]:
    try:
        c.execute(f"ALTER TABLE snapshots ADD COLUMN {col_def}")
    except sqlite3.OperationalError:
        pass
conn.commit()

creds = Credentials.from_authorized_user_info(json.loads(os.environ["YOUTUBE_TOKEN"]))
yt_analytics = build("youtubeAnalytics", "v2", credentials=creds)

now_utc = datetime.now(timezone.utc)
today_str = now_utc.strftime("%Y-%m-%d")

# Fetch channel-level returning vs new viewers (last 28 days, where supported)
returning_summary = "Unavailable via API for current channel permissions"
try:
    start_28d = (now_utc - timedelta(days=28)).strftime("%Y-%m-%d")
    rv_rep = yt_analytics.reports().query(
        ids="channel==MINE",
        startDate=start_28d,
        endDate=today_str,
        dimensions="newOrReturningViewer",
        metrics="views,estimatedMinutesWatched"
    ).execute()
    if rv_rep.get("rows"):
        returning_summary = ", ".join(f"{r[0]}: {int(r[1]):,} views ({round(float(r[2]), 1)} watch mins)" for r in rv_rep["rows"])
except HttpError as e:
    returning_summary = f"Not supported for this report window ({e.resp.status})"

# Fetch top traffic sources (last 28 days)
traffic_summary = []
try:
    start_28d = (now_utc - timedelta(days=28)).strftime("%Y-%m-%d")
    ts_rep = yt_analytics.reports().query(
        ids="channel==MINE",
        startDate=start_28d,
        endDate=today_str,
        dimensions="insightTrafficSourceType",
        metrics="views,estimatedMinutesWatched",
        sort="-views"
    ).execute()
    for r in ts_rep.get("rows", [])[:6]:
        traffic_summary.append((r[0], int(r[1]), round(float(r[2]), 1)))
except HttpError:
    pass

# Inspect latest snapshot per video and enrich with retention curve + diagnosis
rows = c.execute("""
    SELECT s.id, v.video_id, v.title, v.pillar, v.format, v.experiment_bucket, v.duration_sec,
           v.published_at, v.hook_line, s.age_days, s.window_label, s.views, s.watch_time_min,
           s.avg_view_duration_sec, s.avg_view_percentage, s.subs_gained, s.shares, s.impressions, s.ctr_percent
    FROM videos v
    JOIN snapshots s ON v.video_id = s.video_id
    WHERE s.id IN (SELECT MAX(id) FROM snapshots GROUP BY video_id)
""").fetchall()

cols = [
    "snap_id", "video_id", "title", "pillar", "format", "experiment_bucket", "duration_sec",
    "published_at", "hook_line", "age_days", "window_label", "views", "watch_time_min",
    "avg_view_duration_sec", "avg_view_percentage", "subs_gained", "shares", "impressions", "ctr_percent"
]
records = [dict(zip(cols, r)) for r in rows]

# Probe retention curves for top 15 recent videos to stay well inside API quotas
for rec in sorted(records, key=lambda x: x["published_at"], reverse=True)[:15]:
    time.sleep(0.2)
    pub_date = rec["published_at"][:10]
    drop_note = "Retention curve unavailable"
    curve_json = "[]"
    try:
        ret_rep = yt_analytics.reports().query(
            ids="channel==MINE",
            startDate=pub_date,
            endDate=today_str,
            dimensions="elapsedVideoTimeRatio",
            metrics="audienceWatchRatio,relativeRetentionPerformance",
            filters=f"video=={rec['video_id']}"
        ).execute()
        r_rows = ret_rep.get("rows", [])
        if r_rows:
            curve_json = json.dumps([{"pct": round(float(x[0]) * 100), "watch": round(float(x[1]) * 100, 1)} for x in r_rows[::5]])
            early = [float(x[1]) for x in r_rows if float(x[0]) <= 0.15]
            mid = [float(x[1]) for x in r_rows if 0.35 <= float(x[0]) <= 0.65]
            early_avg = round((sum(early) / len(early)) * 100, 1) if early else 0.0
            mid_avg = round((sum(mid) / len(mid)) * 100, 1) if mid else 0.0
            drop_note = f"First 15% watch ratio: {early_avg}% | Mid-video (35–65%) watch ratio: {mid_avg}%"
    except HttpError:
        pass
    rec["retention_drop_point"] = drop_note
    c.execute("UPDATE snapshots SET retention_curve_json = ?, retention_drop_point = ? WHERE id = ?", (curve_json, drop_note, rec["snap_id"]))

# Classify exact bottleneck diagnosis per video against its format cohort
by_fmt = {}
for r in records:
    by_fmt.setdefault(r["format"], []).append(r)

for fmt, grp in by_fmt.items():
    med_views = sorted(x["views"] for x in grp)[len(grp) // 2]
    med_ret = sorted(x["avg_view_percentage"] for x in grp)[len(grp) // 2]
    med_sub = sorted((x["subs_gained"] / max(x["views"], 1)) for x in grp)[len(grp) // 2]
    for x in grp:
        sub_r = x["subs_gained"] / max(x["views"], 1)
        ctr = x["ctr_percent"]
        imp = x["impressions"] or 0
        if imp >= 500 and ctr is not None and ctr < 3.5:
            diag = "HIGH_IMPRESSIONS_LOW_CTR (Packaging/Title/Thumbnail bottleneck)"
        elif ctr is not None and ctr >= 5.0 and x["avg_view_percentage"] < med_ret * 0.75:
            diag = "GOOD_CTR_POOR_OPENING_RETENTION (0–5s hook mismatch)"
        elif x["avg_view_percentage"] >= med_ret * 1.15 and x["views"] < med_views * 0.6:
            diag = "STRONG_RETENTION_LIMITED_REACH (Topic search demand / metadata bottleneck)"
        elif x["views"] >= med_views * 1.2 and sub_r < med_sub * 0.5:
            diag = "HIGH_VIEWS_LOW_SUB_CONVERSION (Weak ending CTA / brand payoff)"
        elif x["avg_view_percentage"] >= med_ret * 1.15 and sub_r >= med_sub * 1.2:
            diag = "HIGH_RETENTION_HIGH_CONVERSION_WINNER (Scale & build sequel)"
        else:
            diag = "BASELINE_COHORT_PERFORMANCE"
        x["diagnosis_label"] = diag
        c.execute("UPDATE snapshots SET diagnosis_label = ? WHERE id = ?", (diag, x["snap_id"]))

conn.commit()

# Build Section 3 Age-Matched Bottleneck Report
def summarize_cohort(fmt_name, items):
    if len(items) < 3:
        return [f"### Format: `{fmt_name}` — **INSUFFICIENT DATA** (Only {len(items)} videos tracked; need >= 5 comparable videos)"]
    out = [f"### Format: `{fmt_name}` ({len(items)} Tracked Videos)"]
    by_win = {}
    for it in items:
        by_win.setdefault(it["window_label"], []).append(it)
    for win, w_items in by_win.items():
        avg_v = int(sum(x["views"] for x in w_items) / len(w_items))
        avg_r = round(sum(x["avg_view_percentage"] for x in w_items) / len(w_items), 1)
        tot_s = sum(x["subs_gained"] for x in w_items)
        out.append(f"- **Age Window `{win}` ({len(w_items)} videos):** Avg Views = {avg_v:,} | Avg Retention = {avg_r}% | Total Subs Gained = +{tot_s}")
    top_ret = sorted(items, key=lambda x: x["avg_view_percentage"], reverse=True)[:3]
    out.append("- **Highest Retention Videos:** " + " ; ".join(f"`{t['title'][:40]}` ({t['avg_view_percentage']}%, +{t['subs_gained']} subs)" for t in top_ret))
    top_share = sorted(items, key=lambda x: x["shares"], reverse=True)[:2]
    if any(s["shares"] > 0 for s in top_share):
        out.append("- **Most Shared Stories:** " + " ; ".join(f"`{s['title'][:40]}` ({s['shares']} shares)" for s in top_share if s["shares"] > 0))
    return out

# IST Hour Performance Breakdown
ist_buckets = {}
for r in records:
    pub_dt = datetime.fromisoformat(r["published_at"].replace("Z", "+00:00")) + timedelta(hours=5, minutes=30)
    hr_lbl = f"{pub_dt.hour:02d}:00 IST"
    b = ist_buckets.setdefault(hr_lbl, {"cnt": 0, "views": 0, "ret": 0.0, "subs": 0})
    b["cnt"] += 1; b["views"] += r["views"]; b["ret"] += r["avg_view_percentage"]; b["subs"] += r["subs_gained"]

md = [
    "# KHALEEL THE MOTIVATION — RETENTION & BOTTLENECK DIAGNOSIS",
    f"*Generated: {now_utc.strftime('%Y-%m-%d %H:%M UTC')} | Total Tracked Videos: {len(records)}*",
    "",
    "## 1. Returning Viewers & Traffic Sources (Last 28 Days)",
    f"- **New vs Returning Viewers:** {returning_summary}",
    "- **Top Traffic Sources:** " + (", ".join(f"`{t[0]}` ({t[1]:,} views, {t[2]} watch mins)" for t in traffic_summary) if traffic_summary else "Insufficient API traffic source data"),
    "",
    "## 2. Age-Matched Cohort Performance (Shorts vs Long vs Documentary)"
]
for fmt_key in ["short", "long", "documentary"]:
    md.extend(summarize_cohort(fmt_key, by_fmt.get(fmt_key, [])))
    md.append("")

md.extend([
    "## 3. Publishing Time Slot Analysis (IST)",
    "| Publish Hour (IST) | Videos | Avg Views | Avg Retention % | Total Subs Gained |",
    "| :--- | :---: | :---: | :---: | :---: |"
])
for hr, st in sorted(ist_buckets.items(), key=lambda kv: kv[1]["subs"], reverse=True):
    md.append(f"| {hr} | {st['cnt']} | {int(st['views'] / st['cnt']):,} | {round(st['ret'] / st['cnt'], 1)}% | +{st['subs']} |")

md.extend(["", "## 4. Video-Level Bottleneck Diagnoses (Recent Cohort)"])
for r in sorted(records, key=lambda x: x["published_at"], reverse=True)[:15]:
    md.append(f"- **{r['title']}** (`{r['format']}` | `{r['window_label']}`) — {r['views']:,} views | {r['avg_view_percentage']}% ret | +{r['subs_gained']} subs -> **{r['diagnosis_label']}** ({r.get('retention_drop_point', '')})")

with open(REPORT_PATH, "w", encoding="utf-8") as f:
    f.write("\n".join(md) + "\n")

conn.close()
print("2. DONE! Saved RETENTION_DIAGNOSIS.md cleanly!", flush=True)
