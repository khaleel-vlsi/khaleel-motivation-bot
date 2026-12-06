import os, json
from datetime import datetime, timedelta, timezone
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

meta = json.load(open("video_meta.json", encoding="utf-8"))
creds = Credentials.from_authorized_user_info(json.loads(os.environ["YOUTUBE_TOKEN"]))
youtube = build("youtube", "v3", credentials=creds)

ch_info = youtube.channels().list(part="snippet,contentDetails", mine=True).execute()
items = ch_info.get("items", [])
ch_title = next(iter(items)).get("snippet", {}).get("title", "Khaleel The Motivation") if items else "No Channel Found"
print("5. Uploading to Channel:", ch_title, flush=True)

occupied_utc = []
try:
    if items:
        uploads_pl = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        pl_res = youtube.playlistItems().list(part="contentDetails", playlistId=uploads_pl, maxResults=40).execute()
        recent_ids = [it["contentDetails"]["videoId"] for it in pl_res.get("items", [])]
        if recent_ids:
            v_res = youtube.videos().list(part="status", id=",".join(recent_ids)).execute()
            for v in v_res.get("items", []):
                pub_at = v.get("status", {}).get("publishAt")
                if pub_at:
                    occupied_utc.append(datetime.fromisoformat(pub_at.replace("Z", "+00:00")))
except Exception as e:
    print("5A. Existing schedule check note:", e, flush=True)

if os.path.exists("video_registry.jsonl"):
    for line in open("video_registry.jsonl", encoding="utf-8"):
        if line.strip():
            rec = json.loads(line)
            if rec.get("scheduled_ist"):
                try:
                    occupied_utc.append(datetime.fromisoformat(rec["scheduled_ist"]).astimezone(timezone.utc))
                except Exception:
                    pass

def is_slot_free(candidate_ist):
    cand_utc = candidate_ist.astimezone(timezone.utc)
    return all(abs((cand_utc - occ).total_seconds()) >= 1800 for occ in occupied_utc)

IST = timezone(timedelta(hours=5, minutes=30))
now_ist = datetime.now(IST)
mode = meta.get("mode", "short")
target_ist = None

if mode == "documentary":
    days_ahead = (6 - now_ist.weekday()) % 7
    for week_offset in range(0, 8):
        cand = now_ist.replace(hour=11, minute=0, second=0, microsecond=0) + timedelta(days=days_ahead + week_offset * 7)
        if cand > now_ist + timedelta(minutes=25) and is_slot_free(cand):
            target_ist = cand; break
elif mode == "long":
    for day_offset in range(0, 14):
        cand = now_ist.replace(hour=18, minute=30, second=0, microsecond=0) + timedelta(days=day_offset)
        if cand > now_ist + timedelta(minutes=25) and is_slot_free(cand):
            target_ist = cand; break
else:
    short_slots = [(8, 0), (11, 30), (15, 0), (20, 30), (22, 0)]
    for day_offset in range(0, 14):
        base_day = now_ist + timedelta(days=day_offset)
        for hr, mn in short_slots:
            cand = base_day.replace(hour=hr, minute=mn, second=0, microsecond=0)
            if cand > now_ist + timedelta(minutes=25) and is_slot_free(cand):
                target_ist = cand; break
        if target_ist:
            break

if not target_ist:
    target_ist = now_ist + timedelta(hours=1)

publish_at_utc = target_ist.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
print(f"5B. Verified open peak slot: {target_ist.strftime('%Y-%m-%d %I:%M %p IST')} ({publish_at_utc})", flush=True)

body_data = dict(
    snippet=dict(title=meta["title"], description=meta["description"], tags=meta["tags"], categoryId="27"),
    status=dict(privacyStatus="private", publishAt=publish_at_utc, selfDeclaredMadeForKids=False)
)
vid_res = youtube.videos().insert(part="snippet,status", body=body_data, media_body=MediaFileUpload("youtube_ready_video.mp4", chunksize=-1, resumable=True)).execute()
vid_id = vid_res.get("id")
yt_link = f"https://youtu.be/{vid_id}"
print("6. SCHEDULED VIDEO:", yt_link, "for", target_ist.strftime("%Y-%m-%d %I:%M %p IST"), flush=True)

# Auto-assign to matching Storytelling Pillar Playlist
try:
    pillar_title = meta.get("pillar", "Khaleel Motivational Stories")
    pls = youtube.playlists().list(part="snippet", mine=True, maxResults=25).execute().get("items", [])
    pl_id = next((p["id"] for p in pls if p["snippet"]["title"].strip().lower() == pillar_title.strip().lower()), None)
    if not pl_id:
        new_pl = youtube.playlists().insert(part="snippet,status", body=dict(snippet=dict(title=pillar_title, description=f"{pillar_title} — Khaleel The Motivation"), status=dict(privacyStatus="public"))).execute()
        pl_id = new_pl["id"]
    youtube.playlistItems().insert(part="snippet", body=dict(snippet=dict(playlistId=pl_id, resourceId=dict(kind="youtube#video", videoId=vid_id)))).execute()
    print("6B. Added to Pillar Playlist:", pillar_title, flush=True)
except Exception as e:
    print("6B. Playlist note:", e, flush=True)

# Auto-post initial Telugu engagement question comment
try:
    q_text = meta.get("pinned_question_telugu", "").strip()
    if q_text:
        youtube.commentThreads().insert(part="snippet", body=dict(snippet=dict(videoId=vid_id, topLevelComment=dict(snippet=dict(textOriginal=q_text))))).execute()
        print("6C. Posted initial Telugu discussion comment!", flush=True)
except Exception as e:
    print("6C. Comment note:", e, flush=True)

with open("history.txt", "a", encoding="utf-8") as h:
    h.write(f"{meta['title']} | {ch_title} | {yt_link} | Scheduled: {target_ist.strftime('%Y-%m-%d %H:%M IST')}\n")

with open("video_registry.jsonl", "a", encoding="utf-8") as reg:
    reg.write(json.dumps({
        "video_id": vid_id,
        "title": meta["title"],
        "title_options": meta.get("title_options", [meta["title"]]),
        "thumbnail_concepts": meta.get("thumbnail_concepts", []),
        "pillar": meta.get("pillar", "Unknown"),
        "subject_name": meta.get("subject_name", ""),
        "fact_check_notes": meta.get("fact_check_notes", ""),
        "hook_score": meta.get("hook_score"),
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
