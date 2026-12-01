#!/usr/bin/env python3
"""Gives every event in events.json a picture, saved in pictures/<id>.jpg.

Where the picture comes from, in order:
  1. the event's "image" field (a direct picture link), if set
  2. the main picture of its wiki page (Fandom's page image)
  3. the share picture (og:image) of its "link" or wiki page
The app then downloads pictures/<id>.jpg from this repo, which always works on the phone.
"""
import io
import json
import os
import re
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVENTS = os.path.join(ROOT, "events.json")
PICS = os.path.join(ROOT, "pictures")
UA = "Mozilla/5.0 (HoyoCheck; github.com/sofi05/Hoyocheck)"


def get(url, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=25) as r:
        data = r.read(15 * 1024 * 1024)
        return data if binary else data.decode("utf-8", "replace")


def fandom_image(wiki):
    m = re.match(r"https://([a-z0-9-]+)\.fandom\.com/wiki/(.+)$", wiki or "")
    if not m:
        return None
    title = urllib.parse.unquote(m.group(2)).replace("_", " ")
    api = "https://%s.fandom.com/api.php?%s" % (m.group(1), urllib.parse.urlencode({
        "action": "query", "titles": title, "prop": "pageimages", "piprop": "original|thumbnail",
        "pithumbsize": 1200, "format": "json", "redirects": 1}))
    d = json.loads(get(api))
    for p in (d.get("query") or {}).get("pages", {}).values():
        src = (p.get("thumbnail") or {}).get("source") or (p.get("original") or {}).get("source")
        if src:
            return src
    return None


def og_image(url):
    html = get(url)
    for key in ("og:image", "twitter:image"):
        m = re.search(r'<meta[^>]+(?:property|name)=["\']%s["\'][^>]*>' % re.escape(key), html, re.I)
        if m:
            c = re.search(r'content=["\']([^"\']+)["\']', m.group(0), re.I)
            if c:
                return urllib.parse.urljoin(url, c.group(1).replace("&amp;", "&"))
    return None


def save_jpeg(raw, path):
    from PIL import Image
    im = Image.open(io.BytesIO(raw))
    im = im.convert("RGB")
    if im.width > 1000:
        im = im.resize((1000, round(im.height * 1000 / im.width)))
    im.save(path, "JPEG", quality=84, optimize=True)


def game_icons():
    """games.json: each game's "icon" is a store page (its share picture is the app icon) or a picture link."""
    path = os.path.join(ROOT, "games.json")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    out_dir = os.path.join(PICS, "games")
    os.makedirs(out_dir, exist_ok=True)
    changed = False
    for g in doc.get("games", []):
        gid = g.get("id", "")
        if not re.match(r"^[a-z0-9_-]+$", gid) or not g.get("icon"):
            continue
        out = os.path.join(out_dir, gid + ".png")
        if os.path.exists(out) and g.get("iconFile") and g.get("iconFrom") == g["icon"]:
            continue
        try:
            src = g["icon"]
            raw = get(src, binary=True)
            if raw[:1] == b"<" or b"<html" in raw[:500].lower():
                src = og_image(src)
                raw = get(src, binary=True)
            from PIL import Image
            im = Image.open(io.BytesIO(raw)).convert("RGBA")
            side = min(im.width, im.height)
            im = im.crop(((im.width - side) // 2, (im.height - side) // 2, (im.width + side) // 2, (im.height + side) // 2)).resize((128, 128))
            im.save(out, "PNG", optimize=True)
            g["iconFile"] = "pictures/games/%s.png" % gid
            g["iconFrom"] = g["icon"]
            changed = True
            print("icon for", gid)
        except Exception as x:
            print("  icon %s: %s" % (gid, type(x).__name__))
    if changed:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
            f.write("\n")


def main():
    game_icons()
    with open(EVENTS, encoding="utf-8") as f:
        doc = json.load(f)
    os.makedirs(PICS, exist_ok=True)
    changed = False
    for e in doc.get("events", []):
        eid = e.get("id")
        if not eid or not re.match(r"^[A-Za-z0-9_-]+$", eid):
            continue
        path = os.path.join(PICS, eid + ".jpg")
        want = e.get("image") or ""
        if os.path.exists(path) and e.get("picture") and (not want or e.get("pictureFrom") == want):
            continue
        src = None
        tries = []
        if want:
            tries.append(lambda: want)
        if e.get("wiki"):
            tries.append(lambda: fandom_image(e["wiki"]))
        for u in (e.get("link"), e.get("wiki")):
            if u:
                tries.append(lambda u=u: og_image(u))
        for t in tries:
            try:
                src = t()
            except Exception as x:
                print("  %s: %s" % (eid, type(x).__name__))
                src = None
            if src and "logo" not in src.lower() and "wordmark" not in src.lower():
                break
            src = None
        if not src:
            print("no picture found for", eid)
            continue
        try:
            save_jpeg(get(src, binary=True), path)
        except Exception as x:
            print("  %s: couldn't save (%s)" % (eid, type(x).__name__))
            continue
        e["picture"] = "pictures/%s.jpg" % eid
        e["pictureFrom"] = want or src
        changed = True
        print("picture for", eid)
    if changed:
        with open(EVENTS, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
            f.write("\n")


if __name__ == "__main__":
    main()
