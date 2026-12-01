#!/usr/bin/env python3
"""Downloads the pages listed in research.txt (one link per line) so Claude can read them.
Fandom pages are fetched as wiki text through the wiki's API; other pages as HTML.
The files go to the separate "research" branch, never to main."""
import json, os, re, sys, urllib.parse, urllib.request
UA = "Mozilla/5.0 (HoyoCheck research; github.com/sofi05/Hoyocheck)"
out = sys.argv[1]
os.makedirs(out, exist_ok=True)
for line in open("research.txt", encoding="utf-8"):
    url = line.strip()
    if not url or url.startswith("#"):
        continue
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", url.split("://", 1)[-1])[:120]
    try:
        m = re.match(r"https://([a-z0-9-]+)\.fandom\.com/wiki/(.+)$", url)
        if m:
            api = "https://%s.fandom.com/api.php?%s" % (m.group(1), urllib.parse.urlencode(
                {"action": "parse", "page": urllib.parse.unquote(m.group(2)), "prop": "wikitext", "format": "json", "redirects": 1}))
            d = json.loads(urllib.request.urlopen(urllib.request.Request(api, headers={"User-Agent": UA}), timeout=30).read())
            text = (d.get("parse") or {}).get("wikitext", {}).get("*") or json.dumps(d)[:2000]
            name += ".wiki.txt"
        else:
            text = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA.replace("HoyoCheck research", "Chrome/124")}), timeout=30).read().decode("utf-8", "replace")
            name += ".html"
        open(os.path.join(out, name), "w", encoding="utf-8").write(text)
        print("ok", url, len(text))
    except Exception as e:
        print("failed", url, type(e).__name__, e)
