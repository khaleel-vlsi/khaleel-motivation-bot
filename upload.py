import os, json
from datetime import datetime, timedelta, timezone
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

meta = json.load(open("video_meta.json", encoding="utf-8"))
creds = Credentials.from_authorized_user_info(json.loads(os.environ["YOUTUBE_TOKEN"]))
youtube = build("youtube", "v3", credentials=creds)

ch_info = youtube.channels().list(part="snippet", mine=True).execute()
items = ch_info.get("items", [])
ch_title = next(iter(items)).get("snippet", {}).get("title", "Khaleel The Motivation") if items else "No Channel Found"
print("5. Uploading to Channel:", ch_title, flush=True)

# Calculate the next exact peak IST release slot (at least 25 mins ahead so HD & captions finish processing)
IST = timezone(timedelta(hours=5, minutes=30))
now_ist = datetime.now(IST)
mode = meta.get("mode", "short")

if mode == "documentary":
    # Next Sunday 11:00 AM IST
    days_ahead = (6 - now_ist.weekday()) % 7
    target_ist = now_ist.replace(hour=11, minute=0, second=0, microsecond=0) + timedelta(days=days_ahead)
    if target_ist <= now_ist + timedelta(minutes=25):
        target_ist += timedelta(days=7)
elif mode == "long":
    # Exact 6:30 PM IST prime evening release
    target_ist = now_ist.replace(hour=18, minute=30, second=0, microsecond=0)
    if target_ist <= now_ist + timedelta(minutes=25):
        target_ist += timedelta(days=1)
else:
    # 5 Peak Telugu Traffic Slots for Shorts: 8:00 AM, 11:30 AM, 3:00 PM, 8:30 PM, 10:00 PM IST
    short_slots = [(8, 0), (11, 30), (15, 0), (20, 30), (22, 0)]
    candidates = []
    for day_offset in (0, 1):
        base_day = now_ist + timedelta(days=day_offset)
        for hr, mn in short_slots:
            cand = base_day.replace(hour=hr, minute=mn, second=0, microsecond=0)
            if cand > now_ist + timedelta(minutes=25):
                candidates.append(cand)
    target_ist = min(candidates)

publish_at_utc = target_ist.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
print(f"5B. Scheduled exact peak release: {target_ist.strftime('%Y-%m-%d %I:%M %p IST')} ({publish_at_utc})", flush=True)

body_data = dict(
    snippet=dict(title=meta["title"], description=meta["description"], tags=meta["tags"], categoryId="27"),
    status=dict(privacyStatus="private", publishAt=publish_at_utc, selfDeclaredMadeForKids=False)
)
vid_res = youtube.videos().insert(part="snippet,status", body=body_data, media_body=MediaFileUpload("youtube_ready_video.mp4", chunksize=-1, resumable=True)).execute()
vid_id = vid_res.get("id")
yt_link = f"https://youtu.be{vid_id}"
print("6. SCHEDULED VIDEO:", yt_link, "for", target_ist.strftime("%I:%M %p IST"), flush=True)

with open("history.txt", "a", encoding="utf-8") as h:
    h.write(f"{meta['title']} | {ch_title} | {yt_link} | Scheduled: {target_ist.strftime('%Y-%m-%d %H:%M IST')}\n")

with open("video_registry.jsonl", "a", encoding="utf-8") as reg:
    reg.write(json.dumps({
        "video_id": vid_id,
        "title": meta["title"],
        "title_options": meta.get("title_options", [meta["title"]]),
        "thumbnail_concepts": meta.get("thumbnail_concepts", []),
        "pillar": meta.get("pillar", "Unknown"),
        "format": mode,
        "experiment_bucket": meta.get("experiment_bucket", "standard"),
        "hook_line": meta.get("script", "").split(".")[0][:140],
        "scheduled_ist": target_ist.isoformat(),
        "published_at": datetime.now(timezone.utc).isoformat()
    }, ensure_ascii=False) + "\n")

youtube.captions().insert(part="snippet", body=dict(snippet=dict(videoId=vid_id, language="en", name="English", isDraft=False)), media_body=MediaFileUpload("captions.srt", mimetype="application/octet-stream")).execute()

if os.path.exists("thumbnail.jpg") and mode in ("long", "documentary"):
    youtube.thumbnails().set(videoId=vid_id, media_body=MediaFileUpload("thumbnail.jpg")).execute()
    print("7. Custom Thumbnail uploaded!", flush=True)
