import os, json
from datetime import datetime, timezone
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

body_data = dict(
    snippet=dict(title=meta["title"], description=meta["description"], tags=meta["tags"], categoryId="27"),
    status=dict(privacyStatus="public")
)
vid_res = youtube.videos().insert(part="snippet,status", body=body_data, media_body=MediaFileUpload("youtube_ready_video.mp4", chunksize=-1, resumable=True)).execute()
vid_id = vid_res.get("id")
yt_link = f"https://youtu.be{vid_id}"
print("6. PUBLISHED VIDEO:", yt_link, flush=True)

with open("history.txt", "a", encoding="utf-8") as h:
    h.write(f"{meta['title']} | {ch_title} | {yt_link}\n")

with open("video_registry.jsonl", "a", encoding="utf-8") as reg:
    reg.write(json.dumps({
        "video_id": vid_id,
        "title": meta["title"],
        "title_options": meta.get("title_options", [meta["title"]]),
        "thumbnail_concepts": meta.get("thumbnail_concepts", []),
        "pillar": meta.get("pillar", "Unknown"),
        "format": meta.get("mode", "short"),
        "experiment_bucket": meta.get("experiment_bucket", "standard"),
        "hook_line": meta.get("script", "").split(".")[0][:140],
        "published_at": datetime.now(timezone.utc).isoformat()
    }, ensure_ascii=False) + "\n")

youtube.captions().insert(part="snippet", body=dict(snippet=dict(videoId=vid_id, language="en", name="English", isDraft=False)), media_body=MediaFileUpload("captions.srt", mimetype="application/octet-stream")).execute()

if os.path.exists("thumbnail.jpg") and meta.get("mode") in ("long", "documentary"):
    youtube.thumbnails().set(videoId=vid_id, media_body=MediaFileUpload("thumbnail.jpg")).execute()
    print("7. Custom Thumbnail uploaded!", flush=True)
