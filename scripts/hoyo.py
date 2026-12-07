#!/usr/bin/env python3
"""HoyoCheck: daily HoYoLAB check-in and automatic code redeeming.

Runs on GitHub Actions. Logins come from the repo's secrets (never printed):
  HOYOLAB_COOKIE    ltoken_v2 / ltuid_v2 (/ ltmid_v2)            -> check-in
  HOYOVERSE_COOKIE  cookie_token_v2 / account_mid_v2 / account_id_v2 -> redeeming codes

Results go to status/checkin.json and status/codes.json for the Pocket Hub app.
They hold only results (done / failed, codes tried), never UIDs or names.

    python3 scripts/hoyo.py checkin   # 13:30 Brazil
    python3 scripts/hoyo.py retry     # 20:30 Brazil, only games that failed
    python3 scripts/hoyo.py codes
"""
import json
import re
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATUS = os.path.join(ROOT, "status")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

GAMES = ["genshin", "hsr", "zzz", "hi3"]
NAMES = {"genshin": "Genshin", "hsr": "Star Rail", "zzz": "ZZZ", "hi3": "HI3"}

CHECKIN = {
    "genshin": {"url": "https://sg-hk4e-api.hoyolab.com/event/sol", "act": "e202102251931481", "info": "/info", "sign": "/sign"},
    "hsr": {"url": "https://sg-public-api.hoyolab.com/event/luna/os", "act": "e202303301540311", "info": "/info", "sign": "/sign"},
    "zzz": {"url": "https://sg-public-api.hoyolab.com/event/luna/zzz/os", "act": "e202406031448091", "info": "/info", "sign": "/sign",
            "headers": {"x-rpc-signgame": "zzz"}},
    "hi3": {"url": "https://sg-public-api.hoyolab.com/event/mani", "act": "e202110291205111", "info": "/info", "sign": "/sign"},
}

# game_biz for account lookups, redeem endpoints, and the code list's game names
REDEEM = {
    "genshin": {"biz": "hk4e_global", "list": "genshin", "origin": "https://genshin.hoyoverse.com",
                "url": "https://sg-hk4e-api.hoyoverse.com/common/apicdkey/api/webExchangeCdkey", "method": "GET"},
    "hsr": {"biz": "hkrpg_global", "list": "hkrpg", "origin": "https://hsr.hoyoverse.com",
            "url": "https://sg-hkrpg-api.hoyoverse.com/common/apicdkey/api/webExchangeCdkeyRisk", "method": "POST",
            "fallback": "https://sg-hkrpg-api.hoyoverse.com/common/apicdkey/api/webExchangeCdkey"},
    "zzz": {"biz": "nap_global", "list": "nap", "origin": "https://zenless.hoyoverse.com",
            "url": "https://public-operation-nap.hoyoverse.com/common/apicdkey/api/webExchangeCdkey", "method": "GET"},
}
CODE_LISTS = ["https://hoyo-codes.seria.moe/codes?game={}", "https://hoyo-codes.seriaati.xyz/codes?game={}"]

LOGIN_CODES = {-100, -1071, -1004, 10001, -10001, -1}
USED = {-2017, -2018}
EXPIRED = {-2001}
INVALID = {-2003, -2004, -2014}
COOLDOWN = {-2016}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def say(*a):
    print(*a, flush=True)


def load(name, default):
    try:
        with open(os.path.join(STATUS, name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save(name, data):
    os.makedirs(STATUS, exist_ok=True)
    with open(os.path.join(STATUS, name), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def clean_cookie(raw):
    """Accepts 'a=b; c=d' (with or without spaces/newlines); returns a tidy header value."""
    parts = []
    for p in (raw or "").replace("\n", ";").split(";"):
        p = p.strip()
        if "=" in p:
            parts.append(p)
    return "; ".join(parts)


def request(url, cookie, method="GET", params=None, body=None, headers=None, origin="https://act.hoyolab.com"):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    h = {
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Origin": origin,
        "Referer": origin + "/",
        "Cookie": cookie,
    }
    if data is not None:
        h["Content-Type"] = "application/json;charset=UTF-8"
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            return {"retcode": -999, "message": "HTTP %s" % e.code}
    except Exception as e:  # network trouble
        return {"retcode": -998, "message": type(e).__name__}


# ---------------------------------------------------------------- check-in

def hoyo_day():
    """HoYoLAB's day starts at 00:00 UTC+8 (13:00 in Brazil)."""
    return datetime.fromtimestamp(time.time() + 8 * 3600, timezone.utc).strftime("%Y-%m-%d")


def checkin(retry=False):
    """First run (13:30 Brazil): checks every game. "Already checked in" means the Google
    script did it; "Checked in" means it hadn't, so this one did.
    Retry run (20:30): only tries games that didn't work earlier today."""
    cookie = clean_cookie(os.environ.get("HOYOLAB_COOKIE"))
    day = hoyo_day()
    prev = load("checkin.json", {})
    same_day = prev.get("day") == day
    out = {"updated": now(), "day": day, "final": bool(retry), "games": {}}
    if not cookie:
        out["error"] = "The HOYOLAB_COOKIE secret is missing"
        save("checkin.json", out)
        say("No HOYOLAB_COOKIE secret")
        return 1
    bad = []
    for g in GAMES:
        old = (prev.get("games") or {}).get(g) if same_day else None
        if retry and old and old.get("result") in ("done", "none"):
            out["games"][g] = old
            say("%-9s %s (from earlier)" % (NAMES[g], old["result"]))
            continue
        c = CHECKIN[g]
        extra = c.get("headers", {})
        r = request(c["url"] + c["sign"], cookie, "POST", params={"lang": "en-us"}, body={"act_id": c["act"]}, headers=extra)
        rc = r.get("retcode")
        data = r.get("data") or {}
        by = None
        if rc == 0 and isinstance(data, dict) and (data.get("gt_result") or {}).get("is_risk"):
            res, msg = "failed", "HoYoLAB asked for a captcha"
        elif rc == 0:
            res, msg = "done", "Checked in by GitHub" + (" (second try)" if retry else "")
            by = "github"
        elif rc == -5003:
            res = "done"
            if old and old.get("by"):
                by, msg = old["by"], old.get("message", "Checked in")
            else:
                by, msg = "google", "Already checked in (your Google script)"
        elif rc in LOGIN_CODES:
            res, msg = "failed", "Login expired or wrong"
        elif rc == -10002:
            res, msg = "none", "No account for this game"
        else:
            res, msg = "failed", str(r.get("message") or "Error %s" % rc)[:120]
        days = None
        info = request(c["url"] + c["info"], cookie, params={"lang": "en-us", "act_id": c["act"]}, headers=extra)
        if info.get("retcode") == 0 and isinstance(info.get("data"), dict):
            days = info["data"].get("total_sign_day")
        out["games"][g] = {"result": res, "by": by, "message": msg, "days": days, "at": now()}
        say("%-9s %s - %s" % (NAMES[g], res, msg))
        if res == "failed":
            bad.append(g)
        time.sleep(2)
    save("checkin.json", out)
    return 0


# ---------------------------------------------------------------- codes

def fetch_codes(name):
    for base in CODE_LISTS:
        try:
            req = urllib.request.Request(base.format(name), headers={"User-Agent": "HoyoCheck (github.com/sofi05/Hoyocheck)"})
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read().decode())
            items = d.get("codes", d) if isinstance(d, dict) else d
            out = []
            for it in items or []:
                if isinstance(it, str):
                    out.append({"code": it, "rewards": ""})
                elif isinstance(it, dict) and it.get("code"):
                    st = str(it.get("status", "OK")).upper()
                    if st in ("OK", "ACTIVE", "VALID", ""):
                        out.append({"code": str(it["code"]).strip(), "rewards": str(it.get("rewards") or "")[:160]})
            return out
        except Exception as e:
            say("Code list %s failed: %s" % (base.split("/")[2], type(e).__name__))
    return None


def get_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", "replace")


def hi3_sources():
    """Active HI3 codes from the wiki's Exchange Rewards page and Pocket Gamer's working list."""
    out = []
    try:
        api = "https://honkaiimpact3.fandom.com/api.php?" + urllib.parse.urlencode(
            {"action": "parse", "page": "Exchange_Rewards", "prop": "wikitext", "format": "json"})
        text = json.loads(get_text(api))["parse"]["wikitext"]["*"]
        active = text.split("==Active==", 1)[1].split("==Legacy==", 1)[0]
        for row in active.split("|-"):
            m = re.search(r"\|'{3}([A-Za-z0-9]{4,20})'{3}", row)
            if not m:
                continue
            items = re.findall(r"\{\{Item\|([^|}]+)[^}]*?quantity=([0-9,]+)", row)
            out.append({"code": m.group(1), "rewards": ", ".join("%s %s" % (q, n) for n, q in items)[:160]})
        say("HI3 wiki: %d active" % len(out))
    except Exception as e:
        say("HI3 wiki failed: %s" % type(e).__name__)
    try:
        html = get_text("https://www.pocketgamer.com/honkai-impact-3rd/codes/")
        part = html.split("New and working", 1)[1].split("Expired codes", 1)[0]
        n = 0
        for li in re.findall(r"<li>(.*?)</li>", part, re.S):
            t = re.sub(r"<[^>]+>", "", li).replace("&nbsp;", " ").replace("&amp;", "&")
            m = re.match(r"\s*([A-Za-z0-9]{4,20})\s*[-–]\s*(.*)$", t.strip())
            if m:
                out.append({"code": m.group(1), "rewards": m.group(2).replace("(new!)", "").strip()[:160]})
                n += 1
        say("HI3 Pocket Gamer: %d working" % n)
    except Exception as e:
        say("HI3 Pocket Gamer failed: %s" % type(e).__name__)
    return out


def merge_codes(*lists):
    seen, out = set(), []
    for lst in lists:
        for c in lst:
            k = c["code"].upper()
            if k not in seen:
                seen.add(k)
                out.append(c)
    return out


def account(g, ltoken, ctoken):
    """Finds the game account (uid + server) for a game. Kept in memory only."""
    biz = REDEEM[g]["biz"]
    tries = []
    if ltoken:
        tries.append(("https://api-os-takumi.hoyolab.com/binding/api/getUserGameRolesByLtoken", ltoken))
    if ctoken:
        tries.append(("https://api-account-os.hoyoverse.com/account/binding/api/getUserGameRolesByCookieToken", ctoken))
    for url, ck in tries:
        r = request(url, ck, params={"game_biz": biz}, origin="https://www.hoyolab.com")
        lst = ((r.get("data") or {}).get("list") or []) if r.get("retcode") == 0 else []
        if lst:
            best = max(lst, key=lambda x: int(x.get("level") or 0))
            return {"uid": str(best.get("game_uid")), "region": best.get("region")}
    return None


def redeem(g, acc, code, cookie):
    c = REDEEM[g]
    params = {"uid": acc["uid"], "region": acc["region"], "lang": "en", "cdkey": code, "game_biz": c["biz"],
              "sLangKey": "en-us", "t": int(time.time() * 1000)}
    if c["method"] == "POST":
        body = {"cdkey": code, "game_biz": c["biz"], "lang": "en", "region": acc["region"], "t": params["t"],
                "uid": acc["uid"], "platform": "4", "device_uuid": None}
        r = request(c["url"], cookie, "POST", body=body, origin=c["origin"])
        if r.get("retcode") in (-999, -998) and c.get("fallback"):
            r = request(c["fallback"], cookie, params=params, origin=c["origin"])
    else:
        r = request(c["url"], cookie, params=params, origin=c["origin"])
    return r


def codes():
    state = load("codes.json", {"codes": [], "hi3": []})
    tried = {(x["game"], x["code"].upper()) for x in state.get("codes", []) if x.get("result") != "waiting"}
    lt = clean_cookie(os.environ.get("HOYOLAB_COOKIE"))
    ct = clean_cookie(os.environ.get("HOYOVERSE_COOKIE"))
    both = "; ".join(x for x in (lt, ct) if x)
    login = "ok" if ct else "missing"
    new_list = []
    redeemed = []

    for g in ("genshin", "hsr", "zzz"):
        lst = fetch_codes(REDEEM[g]["list"])
        if lst is None:
            continue
        fresh = [c for c in lst if (g, c["code"].upper()) not in tried]
        if not fresh:
            continue
        acc = account(g, lt, ct) if ct else None
        if ct and not acc:
            say("%s: no game account found" % NAMES[g])
        for c in fresh:
            entry = {"game": g, "code": c["code"], "rewards": c["rewards"], "at": now()}
            if login != "ok" or not acc:
                entry["result"] = "waiting"
                entry["message"] = "Needs the redeem login" if login != "ok" else "No account for this game"
                new_list.append(entry)
                continue
            for attempt in range(3):
                r = redeem(g, acc, c["code"], both)
                rc = r.get("retcode")
                if rc in COOLDOWN:
                    time.sleep(7)
                    continue
                break
            if rc == 0:
                entry["result"], entry["message"] = "redeemed", "Redeemed"
                redeemed.append("%s %s" % (NAMES[g], c["code"]))
            elif rc in USED:
                entry["result"], entry["message"] = "used", "Already used on your account"
            elif rc in EXPIRED:
                entry["result"], entry["message"] = "expired", "Expired"
            elif rc in INVALID:
                entry["result"], entry["message"] = "invalid", "Not a valid code"
            elif rc in LOGIN_CODES:
                entry["result"], entry["message"] = "waiting", "Redeem login expired"
                login = "expired"
            else:
                entry["result"], entry["message"] = "failed", str(r.get("message") or "Error %s" % rc)[:120]
            say("%-9s %s: %s" % (NAMES[g], c["code"], entry["result"]))
            new_list.append(entry)
            time.sleep(6)  # HoYoverse wants a pause between codes

    # HI3 has no web redeem: just list new codes for the app (wiki + Pocket Gamer + the shared list)
    hi3 = merge_codes(hi3_sources(), fetch_codes("honkai3rd") or [])
    seen = {x["code"].upper() for x in state.get("hi3", [])} | {c.upper() for c in state.get("hi3Seen", [])}
    first = not state.get("hi3")  # the very first list is old codes, not new ones
    hi3_new = [dict({"code": c["code"], "rewards": c["rewards"], "seen": now()}, **({"old": True} if first else {}))
               for c in (hi3 or []) if c["code"].upper() not in seen]

    keep = [x for x in state.get("codes", []) if not (x.get("result") == "waiting" and any(
        n["game"] == x["game"] and n["code"].upper() == x["code"].upper() for n in new_list))]
    state["codes"] = (new_list + keep)[:80]
    state["hi3"] = (hi3_new + state.get("hi3", []))[:80]
    state["hi3Seen"] = sorted(seen | {c["code"].upper() for c in hi3_new})  # never offer a code as new twice
    state["login"] = login
    state["updated"] = now()
    save("codes.json", state)
    say("Login for redeeming: %s · new codes: %d · new HI3 codes: %d" % (login, len(new_list), len(hi3_new)))
    return 0


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "checkin"
    if what == "checkin":
        sys.exit(checkin())
    if what == "retry":
        sys.exit(checkin(retry=True))
    sys.exit(codes())
