import os, re, json, time, sqlite3, logging
from datetime import datetime, timezone
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from google import genai

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("KhaleelGrowthEngine")

DB_PATH = "analytics_history.db"
REGISTRY_PATH = "video_registry.jsonl"
HISTORY_TXT_PATH = "history.txt"
RECS_PATH = "growth_recommendations.json"
REPORT_MD_PATH = "WEEKLY_GROWTH_REPORT.md"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS videos (
            video_id TEXT PRIMARY KEY,
            title TEXT,
            pillar TEXT,
            format TEXT,
            experiment_bucket TEXT,
            duration_sec INTEGER,
            published_at TEXT,
            hook_line TEXT,
            title_options_json TEXT,
            thumbnail_concepts_json TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            video_id TEXT,
            snapshot_date TEXT,
            age_days REAL,
            window_label TEXT,
            views INTEGER,
            watch_time_min REAL,
            avg_view_duration_sec REAL,
            avg_view_percentage REAL,
            subs_gained INTEGER,
            subs_lost INTEGER,
            likes INTEGER,
            comments INTEGER,
            shares INTEGER,
            impressions INTEGER,
            ctr_percent REAL,
            retention_curve_json TEXT,
            UNIQUE(video_id, snapshot_date)
        )
    """)
    conn.commit()
    return conn

def parse_iso_duration(dur_str):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", dur_str or "")
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)

def sync_video_catalog(conn, youtube):
    c = conn.cursor()
    known_meta = {}
    if os.path.exists(REGISTRY_PATH):
        with open(REGISTRY_PATH, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    known_meta[rec["video_id"]] = rec

    if os.path.exists(HISTORY_TXT_PATH):
        with open(HISTORY_TXT_PATH, encoding="utf-8") as f:
            for line in f:
                m = re.search(r"youtu\.be/([A-Za-z0-9_-]{11})", line)
                if m and m.group(1) not in known_meta:
                    vid_id = m.group(1)
                    title_part = line.split("|")[0].strip()
                    known_meta[vid_id] = {
                        "video_id": vid_id,
                        "title": title_part,
                        "pillar": "Legacy / Unclassified",
                        "format": "short" if "#Shorts" in title_part else "long",
                        "experiment_bucket": "baseline_43_48s" if "#Shorts" in title_part else "standard_6m"
                    }

    vid_ids = list(known_meta.keys())
    for i in range(0, len(vid_ids), 50):
        batch = vid_ids[i:i+50]
        try:
            res = youtube.videos().list(part="snippet,contentDetails,statistics", id=",".join(batch)).execute()
            for item in res.get("items", []):
                vid = item["id"]
                meta = known_meta.get(vid, {})
                dur_sec = parse_iso_duration(item.get("contentDetails", {}).get("duration", ""))
                fmt = meta.get("format") or ("short" if dur_sec <= 62 else ("documentary" if dur_sec >= 460 else "long"))
                c.execute("""
                    INSERT OR IGNORE INTO videos (
                        video_id, title, pillar, format, experiment_bucket, duration_sec,
                        published_at, hook_line, title_options_json, thumbnail_concepts_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    vid,
                    item["snippet"]["title"],
                    meta.get("pillar", "Unknown"),
                    fmt,
                    meta.get("experiment_bucket", "standard"),
                    dur_sec,
                    item["snippet"]["publishedAt"],
                    meta.get("hook_line", ""),
                    json.dumps(meta.get("title_options", []), ensure_ascii=False),
                    json.dumps(meta.get("thumbnail_concepts", []), ensure_ascii=False)
                ))
        except HttpError as e:
            log.warning(f"Video metadata sync warning: {e}")
    conn.commit()

def fetch_video_analytics(yt_analytics, youtube, video_id, published_at_iso):
    now_utc = datetime.now(timezone.utc)
    pub_dt = datetime.fromisoformat(published_at_iso.replace("Z", "+00:00"))
    age_days = max((now_utc - pub_dt).total_seconds() / 86400.0, 0.1)
    window_label = "24h" if age_days <= 1.5 else ("7d" if age_days <= 7.5 else ("28d" if age_days <= 28.5 else "lifetime"))

    start_date = pub_dt.strftime("%Y-%m-%d")
    end_date = now_utc.strftime("%Y-%m-%d")

    metrics_data = {
        "views": 0, "watch_time_min": 0.0, "avg_view_duration_sec": 0.0,
        "avg_view_percentage": 0.0, "subs_gained": 0, "subs_lost": 0,
        "likes": 0, "comments": 0, "shares": 0,
        "impressions": None, "ctr_percent": None, "retention_curve": []
    }

    try:
        rep = yt_analytics.reports().query(
            ids="channel==MINE",
            startDate=start_date,
            endDate=end_date,
            metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,subscribersLost,likes,comments,shares",
            filters=f"video=={video_id}"
        ).execute()
        rows = rep.get("rows", [])
        if rows:
            r = rows[0]
            metrics_data.update({
                "views": int(r[0]),
                "watch_time_min": round(float(r[1]), 2),
                "avg_view_duration_sec": round(float(r[2]), 2),
                "avg_view_percentage": round(float(r[3]), 2),
                "subs_gained": int(r[4]),
                "subs_lost": int(r[5]),
                "likes": int(r[6]),
                "comments": int(r[7]),
                "shares": int(r[8])
            })
    except HttpError as e:
        log.warning(f"Core analytics fallback for {video_id}: {e}")
        st = youtube.videos().list(part="statistics", id=video_id).execute().get("items", [])
        if st:
            s = st[0].get("statistics", {})
            metrics_data["views"] = int(s.get("viewCount", 0))
            metrics_data["likes"] = int(s.get("likeCount", 0))
            metrics_data["comments"] = int(s.get("commentCount", 0))

    try:
        imp_rep = yt_analytics.reports().query(
            ids="channel==MINE",
            startDate=start_date,
            endDate=end_date,
            metrics="videoThumbnailImpressions,videoThumbnailImpressionsClickRate",
            filters=f"video=={video_id}"
        ).execute()
        if imp_rep.get("rows"):
            metrics_data["impressions"] = int(imp_rep["rows"][0][0])
            metrics_data["ctr_percent"] = round(float(imp_rep["rows"][0][1]), 2)
    except HttpError:
        pass

    try:
        ret_rep = yt_analytics.reports().query(
            ids="channel==MINE",
            startDate=start_date,
            endDate=end_date,
            dimensions="elapsedVideoTimeRatio",
            metrics="audienceWatchRatio,relativeRetentionPerformance",
            filters=f"video=={video_id}"
        ).execute()
        if ret_rep.get("rows"):
            metrics_data["retention_curve"] = [
                {"ratio": round(float(x[0]), 2), "watch_ratio": round(float(x[1]), 3), "relative": round(float(x[2]), 3)}
                for x in ret_rep["rows"][::5]
            ]
    except HttpError:
        pass

    return age_days, window_label, metrics_data

def classify_cohorts(conn):
    c = conn.cursor()
    rows = c.execute("""
        SELECT v.video_id, v.title, v.pillar, v.format, v.experiment_bucket, v.duration_sec, v.hook_line,
               s.age_days, s.window_label, s.views, s.watch_time_min, s.avg_view_duration_sec,
               s.avg_view_percentage, s.subs_gained, s.shares, s.ctr_percent
        FROM videos v
        JOIN snapshots s ON v.video_id = s.video_id
        WHERE s.id IN (SELECT MAX(id) FROM snapshots GROUP BY video_id)
    """).fetchall()

    cols = ["video_id", "title", "pillar", "format", "experiment_bucket", "duration_sec", "hook_line",
            "age_days", "window_label", "views", "watch_time_min", "avg_view_duration_sec",
            "avg_view_percentage", "subs_gained", "shares", "ctr_percent"]
    records = [dict(zip(cols, r)) for r in rows]

    by_fmt = {}
    for rec in records:
        by_fmt.setdefault(rec["format"], []).append(rec)

    classified = []
    for fmt, group in by_fmt.items():
        if not group:
            continue
        med_ret = sorted(x["avg_view_percentage"] for x in group)[len(group) // 2]
        med_sub_rate = sorted((x["subs_gained"] / max(x["views"], 1)) for x in group)[len(group) // 2]
        med_vel = sorted((x["views"] / max(x["age_days"], 0.5)) for x in group)[len(group) // 2]

        for x in group:
            sub_rate = x["subs_gained"] / max(x["views"], 1)
            vel = x["views"] / max(x["age_days"], 0.5)
            score = (
                0.45 * (x["avg_view_percentage"] / max(med_ret, 1.0)) +
                0.35 * (sub_rate / max(med_sub_rate, 0.0001)) +
                0.20 * (vel / max(med_vel, 1.0))
            )
            x["composite_score"] = round(score, 2)
            x["sub_conversion_per_1k"] = round(sub_rate * 1000, 2)
            x["tier"] = "OUTPERFORMER" if score >= 1.35 and x["views"] >= 100 else ("UNDERPERFORMER" if score < 0.70 and x["age_days"] >= 2.0 else "BASELINE")
            classified.append(x)

