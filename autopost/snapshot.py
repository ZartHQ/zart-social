#!/usr/bin/env python3
"""Save a snapshot of the live @zarthq Instagram profile to profile.json.

The ops dashboard's Home tab shows this, so it always matches what is live.
Runs in the GitHub Action after each posting check. It only rewrites the file
when something changed (new post, counts, bio) or the image links are getting
old (Instagram image links expire after a few days).
"""
import datetime as dt, hashlib, json, os, sys, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "profile.json")
API = "https://graph.facebook.com/v21.0"
REFRESH_HOURS = 12


def get(path, token, params):
    url = f"{API}/{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main():
    sys.path.insert(0, HERE)
    import post  # reuse the .env / environment loading
    env = post.load_env()
    ig, token = env.get("IG_USER_ID"), env.get("IG_TOKEN")
    if not ig or not token:
        sys.exit("IG_USER_ID / IG_TOKEN missing")

    profile = get(ig, token, {"fields": "username,name,biography,website,followers_count,"
                                        "follows_count,media_count,profile_picture_url"})
    media, after = [], None
    while len(media) < 60:
        params = {"fields": "id,media_type,media_product_type,is_shared_to_feed,media_url,thumbnail_url,permalink,timestamp,caption",
                  "limit": 30}
        if after:
            params["after"] = after
        page = get(f"{ig}/media", token, params)
        media += page.get("data", [])
        after = page.get("paging", {}).get("cursors", {}).get("after")
        if not page.get("paging", {}).get("next"):
            break

    posts = [{
        "id": m["id"],
        "type": m.get("media_type"),
        # For videos, the thumbnail is the picture shown in the grid.
        "imageUrl": m.get("thumbnail_url") or m.get("media_url"),
        "permalink": m.get("permalink"),
        "timestamp": m.get("timestamp"),
        "caption": (m.get("caption") or "")[:300],
    } for m in media
        # Reels that were never shared to the profile grid don't show there.
        if not (m.get("media_product_type") == "REELS" and m.get("is_shared_to_feed") is False)]

    # Pinned posts sit first on the live profile (Instagram's API doesn't say which).
    pin_file = os.path.join(HERE, "pinned.json")
    pins = json.load(open(pin_file, encoding="utf-8")).get("ids", []) if os.path.exists(pin_file) else []
    for p in posts:
        p["pinned"] = p["id"] in pins
    posts.sort(key=lambda p: pins.index(p["id"]) if p["id"] in pins else len(pins))

    # What counts as "changed": ids, counts and text, not the expiring image links.
    shape = {k: profile.get(k) for k in ("username", "name", "biography", "website",
                                         "followers_count", "follows_count", "media_count")}
    shape["ids"] = [p["id"] for p in posts]
    sig = hashlib.sha1(json.dumps(shape, sort_keys=True).encode()).hexdigest()

    old = {}
    if os.path.exists(OUT):
        try:
            old = json.load(open(OUT, encoding="utf-8"))
        except ValueError:
            old = {}
    now = dt.datetime.now(dt.timezone.utc)
    fresh = old.get("updatedAt") and now - dt.datetime.fromisoformat(old["updatedAt"]) < dt.timedelta(hours=REFRESH_HOURS)
    if old.get("signature") == sig and fresh:
        print("profile snapshot unchanged")
        return

    snap = {
        "updatedAt": now.isoformat(timespec="seconds"),
        "signature": sig,
        "profile": {
            "username": profile.get("username"),
            "name": profile.get("name"),
            "biography": profile.get("biography"),
            "website": profile.get("website"),
            "followers": profile.get("followers_count"),
            "following": profile.get("follows_count"),
            "posts": profile.get("media_count"),
            "pictureUrl": profile.get("profile_picture_url"),
        },
        "media": posts,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=1)
    print(f"profile snapshot saved: {len(posts)} posts")


if __name__ == "__main__":
    main()
