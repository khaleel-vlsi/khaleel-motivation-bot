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

    # Also pull the channel's last 100 uploaded videos directly from YouTube Uploads Playlist
    try:
        ch_res = youtube.channels().list(part="contentDetails", mine=True).execute()
        uploads_pl = ch_res["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
        next_page = None
        fetched_pl = 0
        while fetched_pl < 100:
            pl_res = youtube.playlistItems().list(
                part="contentDetails,snippet", playlistId=uploads_pl, maxResults=50, pageToken=next_page
            ).execute()
            for it in pl_res.get("items", []):
                vid_id = it["contentDetails"]["videoId"]
                if vid_id not in known_meta:
                    title_part = it["snippet"]["title"]
                    known_meta[vid_id] = {
                        "video_id": vid_id,
                        "title": title_part,
                        "pillar": "Existing Channel Catalog",
                        "format": None,
                        "experiment_bucket": "channel_catalog"
                    }
                fetched_pl += 1
            next_page = pl_res.get("nextPageToken")
            if not next_page:
                break
    except HttpError as e:
        log.warning(f"Uploads playlist scan warning: {e}")

    vid_ids = list(known_meta.keys())
    log.info(f"Syncing metadata for {len(vid_ids)} channel videos...")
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
