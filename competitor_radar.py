import os, json
from datetime import datetime, timedelta, timezone
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from google import genai

print("1. Starting Telugu & Indian Motivational Competitor Outlier Radar...", flush=True)

creds = Credentials.from_authorized_user_info(json.loads(os.environ["YOUTUBE_TOKEN"]))
youtube = build("youtube", "v3", credentials=creds)

my_ch = youtube.channels().list(part="id", mine=True).execute()
my_ch_id = my_ch["items"][0]["id"] if my_ch.get("items") else ""

queries = [
    "telugu motivational stories life changing",
    "telugu mindset discipline success story",
    "telugu real life comeback story",
    "silent discipline psychology telugu",
    "middle class success motivation telugu"
]

published_after = (datetime.now(timezone.utc) - timedelta(days=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
candidate_vids = {}

for q in queries:
    try:
        res = youtube.search().list(
            part="snippet", q=q, type="video", order="viewCount",
            publishedAfter=published_after, relevanceLanguage="te", maxResults=15
        ).execute()
        for it in res.get("items", []):
            vid_id = it["id"]["videoId"]
            ch_id = it["snippet"]["channelId"]
            if ch_id != my_ch_id:
                candidate_vids[vid_id] = ch_id
    except Exception as e:
        print("Search query note:", q, e, flush=True)

vid_ids = list(candidate_vids.keys())[:50]
ch_ids = list(set(candidate_vids.values()))[:50]

ch_subs = {}
for i in range(0, len(ch_ids), 50):
    c_res = youtube.channels().list(part="statistics", id=",".join(ch_ids[i:i+50])).execute()
    for c in c_res.get("items", []):
        ch_subs[c["id"]] = max(int(c.get("statistics", {}).get("subscriberCount", 1000)), 500)

outliers = []
for i in range(0, len(vid_ids), 50):
    v_res = youtube.videos().list(part="snippet,statistics,contentDetails", id=",".join(vid_ids[i:i+50])).execute()
    for v in v_res.get("items", []):
        views = int(v.get("statistics", {}).get("viewCount", 0))
        likes = int(v.get("statistics", {}).get("likeCount", 0))
        ch_id = v["snippet"]["channelId"]
        subs = ch_subs.get(ch_id, 5000)
        outlier_ratio = round(views / float(subs), 2)
        dur_str = v.get("contentDetails", {}).get("duration", "")
        is_short = ("M" not in dur_str and "H" not in dur_str) or "PT1M" in dur_str
        if views >= 10000 and outlier_ratio >= 1.5:
            outliers.append({
                "video_id": v["id"],
                "title": v["snippet"]["title"],
                "channel": v["snippet"]["channelTitle"],
                "format": "short" if is_short else "long",
                "views": views,
                "subs": subs,
                "outlier_multiplier": outlier_ratio,
                "engagement_rate": round((likes / max(views, 1)) * 100, 2)
            })

outliers.sort(key=lambda x: x["outlier_multiplier"], reverse=True)
top_outliers = outliers[:15]
print(f"2. Found {len(top_outliers)} viral Telugu/Indian motivational outliers!", flush=True)

blueprints = []
gemini_key = os.environ.get("GEMINI_API_KEY", "")
if gemini_key and top_outliers:
    client = genai.Client(api_key=gemini_key)
    flash_models = [m.name for m in client.models.list() if "gemini" in m.name and "flash" in m.name and "image" not in m.name and "audio" not in m.name]
    summary_text = "\n".join(f"- [{o['format'].upper()} | {o['outlier_multiplier']}x outlier | {o['views']:,} views] {o['title']}" for o in top_outliers[:10])
    prompt = f"""Analyze these top viral Telugu/Indian motivational outlier videos:
{summary_text}

Extract 6 original, high-converting story angles & hook formulas inspired by why these topics went viral — WITHOUT copying any creator's script.
Return ONLY valid JSON: list of 6 objects, each with "format" ("short" or "long"), "emotional_trigger", "hook_formula", and "original_story_angle"."""
    for model_name in flash_models:
        try:
            raw = client.models.generate_content(model=model_name, contents=prompt).text
            blueprints = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
            break
        except Exception as e:
            print("Blueprint model retry:", model_name, e, flush=True)

out_payload = {
    "updated_at": datetime.now(timezone.utc).isoformat(),
    "outliers": top_outliers,
    "viral_blueprints": blueprints
}
json.dump(out_payload, open("competitor_outliers.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("3. Saved competitor_outliers.json cleanly!", flush=True)
