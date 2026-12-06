import os, json, sqlite3
from datetime import datetime, timezone
from google import genai

conn = sqlite3.connect("analytics_history.db")
c = conn.cursor()
rows = c.execute("SELECT v.video_id, v.title, v.pillar, v.format, v.experiment_bucket, v.duration_sec, v.hook_line, s.age_days, s.window_label, s.views, s.watch_time_min, s.avg_view_duration_sec, s.avg_view_percentage, s.subs_gained, s.shares, s.ctr_percent FROM videos v JOIN snapshots s ON v.video_id = s.video_id WHERE s.id IN (SELECT MAX(id) FROM snapshots GROUP BY video_id)").fetchall()
cols = ["video_id", "title", "pillar", "format", "experiment_bucket", "duration_sec", "hook_line", "age_days", "window_label", "views", "watch_time_min", "avg_view_duration_sec", "avg_view_percentage", "subs_gained", "shares", "ctr_percent"]
records = [dict(zip(cols, r)) for r in rows]

by_fmt = {}
for rec in records:
    by_fmt.setdefault(rec["format"], []).append(rec)

classified = []
for fmt, group in by_fmt.items():
    med_ret = sorted(x["avg_view_percentage"] for x in group)[len(group) // 2]
    med_sub_rate = sorted((x["subs_gained"] / max(x["views"], 1)) for x in group)[len(group) // 2]
    med_vel = sorted((x["views"] / max(x["age_days"], 0.5)) for x in group)[len(group) // 2]
    for x in group:
        sub_rate = x["subs_gained"] / max(x["views"], 1)
        vel = x["views"] / max(x["age_days"], 0.5)
        score = 0.45 * (x["avg_view_percentage"] / max(med_ret, 1.0)) + 0.35 * (sub_rate / max(med_sub_rate, 0.0001)) + 0.20 * (vel / max(med_vel, 1.0))
        x["composite_score"] = round(score, 2)
        x["sub_conversion_per_1k"] = round(sub_rate * 1000, 2)
        x["tier"] = "OUTPERFORMER" if score >= 1.35 and x["views"] >= 100 else ("UNDERPERFORMER" if score < 0.70 and x["age_days"] >= 2.0 else "BASELINE")
        classified.append(x)

classified.sort(key=lambda k: k["composite_score"], reverse=True)
now_utc = datetime.now(timezone.utc)
RECS_PATH = "growth_recommendations.json"
existing_recs = json.load(open(RECS_PATH, encoding="utf-8")) if os.path.exists(RECS_PATH) else {"pending_approval": [], "approved": []}
already_queued = {item["parent_video_id"] for item in existing_recs.get("pending_approval", []) + existing_recs.get("approved", [])}

winners = [x for x in classified if x["tier"] == "OUTPERFORMER"][:3]
gemini_key = os.environ.get("GEMINI_API_KEY", "")
if gemini_key and winners:
    client = genai.Client(api_key=gemini_key)
    flash_models = [m.name for m in client.models.list() if "gemini" in m.name and "flash" in m.name and "image" not in m.name and "audio" not in m.name]
    for w in winners:
        if w["video_id"] in already_queued:
            continue
        prompt = f"You are a YouTube growth strategist & Telugu motivational researcher for 'Khaleel The Motivation'. Outperforming video ({w['format']}): Title={w['title']}, Pillar={w['pillar']}, Views={w['views']}, Retention={w['avg_view_percentage']}%, Subs={w['subs_gained']}. Design 5 distinct, factually verified sequel concepts without repeating the same biography. Return ONLY valid JSON with keys 'evidence_summary' and 'sequels' (list of 5 objects with 'sequel_topic', 'relevance_reason', 'story_outline', 'title_options', 'thumbnail_concepts')."
        for model_name in flash_models:
            try:
                raw = client.models.generate_content(model=model_name, contents=prompt).text
                parsed = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
                existing_recs["pending_approval"].append({"generated_at": now_utc.isoformat(), "status": "AWAITING_MANUAL_APPROVAL", "parent_video_id": w["video_id"], "parent_title": w["title"], "pillar": w["pillar"], "format": w["format"], "metrics": {"views": w["views"], "retention_pct": w["avg_view_percentage"], "subs_gained": w["subs_gained"], "watch_time_min": w["watch_time_min"]}, "evidence_summary": parsed.get("evidence_summary", ""), "sequels": parsed.get("sequels", [])})
                break
            except Exception as e:
                print("Sequel model retry:", model_name, e, flush=True)

json.dump(existing_recs, open(RECS_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

total_views = sum(x["views"] for x in classified)
total_subs = sum(x["subs_gained"] for x in classified)
shorts = [x for x in classified if x["format"] == "short"]
longs = [x for x in classified if x["format"] in ("long", "documentary")]

pillar_stats, bucket_stats = {}, {}
for x in classified:
    p = pillar_stats.setdefault(x["pillar"], {"count": 0, "views": 0, "subs": 0, "ret_sum": 0.0})
    p["count"] += 1; p["views"] += x["views"]; p["subs"] += x["subs_gained"]; p["ret_sum"] += x["avg_view_percentage"]
    b = bucket_stats.setdefault(x["experiment_bucket"], {"count": 0, "views": 0, "subs": 0, "ret_sum": 0.0})
    b["count"] += 1; b["views"] += x["views"]; b["subs"] += x["subs_gained"]; b["ret_sum"] += x["avg_view_percentage"]

lines = ["# KHALEEL THE MOTIVATION — WEEKLY GROWTH & ANALYTICS REPORT", f"*Generated: {now_utc.strftime('%Y-%m-%d %H:%M UTC')} | Tracked Videos: {len(classified)}*", "", "## 1. Channel Snapshot (Tracked Cohort)", f"- **Total Tracked Views:** {total_views:,}", f"- **Total Subscribers Gained:** +{total_subs:,}", f"- **Pending Sequel Series (Manual Approval Queue):** {len(existing_recs.get('pending_approval', []))} sets in `growth_recommendations.json`", "", "## 2. Storytelling Pillar Performance", "| Storytelling Pillar | Videos | Total Views | Avg Retention % | Subs Gained |", "| :--- | :---: | :---: | :---: | :---: |"]
for p_name, st in sorted(pillar_stats.items(), key=lambda kv: kv[1]["subs"], reverse=True):
    lines.append(f"| {p_name} | {st['count']} | {st['views']:,} | {round(st['ret_sum'] / max(st['count'], 1), 1)}% | +{st['subs']} |")

lines.extend(["", "## 3. Format & Duration Experiment Results", "| Experiment Bucket | Videos | Total Views | Avg Retention % | Subs Gained |", "| :--- | :---: | :---: | :---: | :---: |"])
for b_name, bst in sorted(bucket_stats.items(), key=lambda kv: kv[1]["ret_sum"] / max(kv[1]["count"], 1), reverse=True):
    lines.append(f"| `{b_name}` | {bst['count']} | {bst['views']:,} | {round(bst['ret_sum'] / max(bst['count'], 1), 1)}% | +{bst['subs']} |")

lines.extend(["", "## 4. Top Performing Shorts"])
for s in shorts[:5]:
    lines.append(f"- **{s['title']}** (`{s['video_id']}`) — {s['views']:,} views | {s['avg_view_percentage']}% retention | +{s['subs_gained']} subs | Bucket: `{s['experiment_bucket']}`")

lines.extend(["", "## 5. Top Performing Long Videos & Documentaries"])
for l in longs[:5]:
    lines.append(f"- **{l['title']}** (`{l['video_id']}`) — {l['views']:,} views | {l['watch_time_min']} watch mins | {l['avg_view_percentage']}% retention | +{l['subs_gained']} subs")

lines.extend(["", "## 6. Videos Needing Improvement (Low Retention / Conversion Cohort)"])
for u in [x for x in classified if x["tier"] == "UNDERPERFORMER"][:5]:
    lines.append(f"- **{u['title']}** (`{u['video_id']}`) — {u['views']:,} views | {u['avg_view_percentage']}% retention")

with open("WEEKLY_GROWTH_REPORT.md", "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")

conn.close()
print("REPORT READY: WEEKLY_GROWTH_REPORT.md and growth_recommendations.json generated!", flush=True)
