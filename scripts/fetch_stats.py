#!/usr/bin/env python3
"""
Collecte les stats de la team sur Hack The Box, TryHackMe et Root-Me.

Écrit :
  docs/data.json     -> état actuel (lu par la page web)
  docs/history.json  -> un snapshot par jour (pour la progression)

Variables d'environnement (secrets GitHub) :
  HTB_TOKEN        App Token Hack The Box (Profile Settings > App Tokens)
  ROOTME_API_KEY   Clé API Root-Me (https://www.root-me.org/?page=preferences)
  DISCORD_WEBHOOK  (optionnel) URL de webhook pour annoncer les gains de points

Options :
  --debug   affiche les réponses brutes des API (utile si un champ change)
  --demo    génère des fausses données pour tester la page en local
  --no-discord  n'envoie rien sur Discord

Aucune dépendance externe : uniquement la lib standard Python 3.9+.
"""
import datetime as dt
import json
import os
import pathlib
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
MEMBERS_FILE = ROOT / "members.json"
DATA_FILE = ROOT / "docs" / "data.json"
HISTORY_FILE = ROOT / "docs" / "history.json"

PLATFORMS = ["htb", "thm", "rootme"]
PLATFORM_NAMES = {"htb": "Hack The Box", "thm": "TryHackMe", "rootme": "Root-Me"}
HISTORY_DAYS = 120
UA = "Mozilla/5.0 (compatible; CTF-Team-Leaderboard/1.0)"
DEBUG = "--debug" in sys.argv


# --------------------------------------------------------------------------- #
# Utilitaires HTTP
# --------------------------------------------------------------------------- #
def http_json(url, headers=None, cookies=None, retries=3):
    h = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        h.update(headers)
    if cookies:
        h["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    last_err = None
    for attempt in range(retries):
        req = urllib.request.Request(url, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                body = r.read().decode("utf-8", "replace")
                if DEBUG:
                    print(f"  [debug] {url}\n  {body[:800]}\n")
                return json.loads(body)
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (429, 502, 503, 504):  # rate limit / temporaire
                wait = 5 * (attempt + 1)
                print(f"  HTTP {e.code} sur {url}, nouvel essai dans {wait}s")
                time.sleep(wait)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = e
            time.sleep(3)
    raise RuntimeError(f"échec après {retries} essais : {last_err}")


def pick(d, *keys, default=None):
    """Renvoie la première clé présente et non vide (les API changent souvent de nom de champ)."""
    for k in keys:
        if isinstance(d, dict) and d.get(k) not in (None, ""):
            return d[k]
    return default


def to_int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- #
# Plateformes
# --------------------------------------------------------------------------- #
def fetch_htb(user_id):
    token = os.environ.get("HTB_TOKEN")
    if not token:
        raise RuntimeError("HTB_TOKEN manquant")
    d = http_json(
        f"https://labs.hackthebox.com/api/v4/user/profile/basic/{user_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    p = d.get("profile", d)
    owns_user = to_int(pick(p, "user_owns")) or 0
    owns_sys = to_int(pick(p, "system_owns")) or 0
    return {
        "points": to_int(pick(p, "points")) or 0,
        "rank": to_int(pick(p, "ranking")),           # classement mondial
        "title": pick(p, "rank"),                     # "Hacker", "Pro Hacker"...
        "detail": f"{owns_user} user / {owns_sys} root",
        "solved": owns_user + owns_sys,
        "url": f"https://app.hackthebox.com/profile/{user_id}",
    }


def fetch_thm(username):
    q = urllib.parse.quote(username)
    d = http_json(f"https://tryhackme.com/api/v2/public-profile?username={q}")
    p = d.get("data", d) if isinstance(d, dict) else {}
    if isinstance(p, dict) and "user" in p and isinstance(p["user"], dict):
        p = {**p, **p["user"]}
    points = to_int(pick(p, "totalPoints", "points", "score"))
    rooms = to_int(pick(p, "completedRoomsNumber", "completedRooms", "roomsCompleted"))
    rank = to_int(pick(p, "rank", "userRank"))
    if points is None and rank is None:
        # ancienne API, renvoie au moins le rang
        try:
            old = http_json(f"https://tryhackme.com/api/user/rank/{q}")
            rank = to_int(pick(old, "userRank"))
        except Exception:
            pass
    if points is None and rank is None:
        raise RuntimeError("profil introuvable ou réponse inattendue (lance avec --debug)")
    return {
        "points": points or 0,
        "rank": rank,
        "title": pick(p, "levelName", "level"),
        "detail": f"{rooms} rooms" if rooms is not None else "",
        "solved": rooms or 0,
        "url": f"https://tryhackme.com/p/{q}",
    }


def fetch_rootme(user_id):
    key = os.environ.get("ROOTME_API_KEY")
    if not key:
        raise RuntimeError("ROOTME_API_KEY manquant")
    d = http_json(f"https://api.www.root-me.org/auteurs/{user_id}", cookies={"api_key": key})
    if isinstance(d, list):
        d = d[0] if d else {}
    validations = d.get("validations") or []
    return {
        "points": to_int(pick(d, "score")) or 0,
        "rank": to_int(pick(d, "position")),
        "title": pick(d, "rang"),
        "detail": f"{len(validations)} challenges",
        "solved": len(validations),
        "url": f"https://www.root-me.org/{urllib.parse.quote(str(pick(d, 'nom', default=user_id)))}",
    }


FETCHERS = {
    "htb": ("htb_id", fetch_htb, 0.5),
    "thm": ("thm_username", fetch_thm, 0.5),
    "rootme": ("rootme_id", fetch_rootme, 2.0),  # Root-Me limite fort les requêtes
}


# --------------------------------------------------------------------------- #
# Calculs
# --------------------------------------------------------------------------- #
def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def snapshot_ago(history, days):
    """Snapshot le plus proche de 'il y a N jours' (ou le plus ancien dispo)."""
    if not history:
        return {}
    target = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    older = [d for d in sorted(history) if d <= target]
    key = older[-1] if older else sorted(history)[0]
    return history[key]


def compute(members_stats, history):
    # Score global : chaque plateforme est ramenée sur 1000 (meilleur de la team = 1000)
    # pour que les échelles de points différentes restent comparables.
    best = {p: max((m["platforms"].get(p, {}).get("points") or 0) for m in members_stats) or 1
            for p in PLATFORMS}
    week = snapshot_ago(history, 7)
    month = snapshot_ago(history, 30)
    for m in members_stats:
        total = 0
        for p in PLATFORMS:
            s = m["platforms"].get(p)
            if not s:
                continue
            total += (s.get("points") or 0) / best[p] * 1000
            for label, snap in (("delta_7d", week), ("delta_30d", month)):
                old = snap.get(m["pseudo"], {}).get(p)
                s[label] = (s.get("points") or 0) - old if old is not None else 0
        m["global_score"] = round(total)
        m["delta_7d"] = sum(s.get("delta_7d", 0) for s in m["platforms"].values())
    members_stats.sort(key=lambda m: m["global_score"], reverse=True)
    return members_stats


def update_history(history, members_stats):
    today = dt.date.today().isoformat()
    history[today] = {
        m["pseudo"]: {p: s.get("points") for p, s in m["platforms"].items()}
        for m in members_stats
    }
    keep = sorted(history)[-HISTORY_DAYS:]
    return {k: history[k] for k in keep}


# --------------------------------------------------------------------------- #
# Discord
# --------------------------------------------------------------------------- #
def notify_discord(old_data, new_members):
    url = os.environ.get("DISCORD_WEBHOOK")
    if not url or "--no-discord" in sys.argv:
        return
    old = {m["pseudo"]: m for m in old_data.get("members", [])}
    lines = []
    for m in new_members:
        prev = old.get(m["pseudo"])
        if not prev:
            continue
        for p, s in m["platforms"].items():
            before = prev.get("platforms", {}).get(p, {}).get("points")
            if before is not None and (s.get("points") or 0) > before:
                lines.append(f"🚩 **{m['pseudo']}** +{s['points'] - before} pts sur {PLATFORM_NAMES[p]} "
                             f"({s['points']} pts)")
    old_order = [m["pseudo"] for m in old_data.get("members", [])]
    new_order = [m["pseudo"] for m in new_members]
    for i, name in enumerate(new_order):
        if name in old_order and old_order.index(name) > i and i < len(old_order):
            passed = old_order[i]
            if passed != name:
                lines.append(f"⚔️ **{name}** passe devant **{passed}** au classement général (#{i + 1})")
    if not lines:
        return
    podium = " · ".join(f"{['🥇', '🥈', '🥉'][i]} {m['pseudo']}" for i, m in enumerate(new_members[:3]))
    content = "\n".join(lines[:15]) + f"\n\n{podium}"
    site = os.environ.get("SITE_URL")
    if site:
        content += f"\n<{site}>"
    req = urllib.request.Request(
        url,
        data=json.dumps({"username": "CTF Leaderboard", "content": content}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": UA},
    )
    try:
        urllib.request.urlopen(req, timeout=15)
        print(f"Discord : {len(lines)} message(s) envoyé(s)")
    except Exception as e:
        print(f"Discord : échec ({e})")


# --------------------------------------------------------------------------- #
# Mode démo
# --------------------------------------------------------------------------- #
def demo():
    rnd = random.Random(42)
    names = ["Neo", "Trinity", "Morpheus", "Cypher", "Tank", "Switch", "Apoc", "Mouse"]
    history = {}
    base = {n: {"htb": rnd.randint(20, 400), "thm": rnd.randint(500, 40000),
                "rootme": rnd.randint(100, 4000)} for n in names}
    for n in ("Tank", "Mouse"):
        base[n]["rootme"] = None
    base["Switch"]["htb"] = None
    for i in range(45, -1, -1):
        day = (dt.date.today() - dt.timedelta(days=i)).isoformat()
        for n in names:
            for p in PLATFORMS:
                if base[n][p] is not None and rnd.random() < 0.35:
                    base[n][p] += {"htb": rnd.randint(5, 30), "thm": rnd.randint(50, 600),
                                   "rootme": rnd.randint(10, 60)}[p]
        history[day] = {n: {p: v for p, v in base[n].items() if v is not None} for n in names}
    members = []
    for n in names:
        plats = {}
        for p in PLATFORMS:
            v = base[n][p]
            if v is None:
                continue
            solved = {"htb": v // 12, "thm": v // 250, "rootme": v // 25}[p]
            plats[p] = {
                "points": v, "rank": rnd.randint(500, 90000),
                "title": {"htb": "Hacker", "thm": f"[0x{rnd.randint(4, 12):X}]", "rootme": "hacker"}[p],
                "detail": {"htb": f"{solved // 2} user / {solved - solved // 2} root",
                           "thm": f"{solved} rooms", "rootme": f"{solved} challenges"}[p],
                "solved": solved, "url": "#",
            }
        members.append({"pseudo": n, "platforms": plats, "errors": {}})
    return members, history


# --------------------------------------------------------------------------- #
def main():
    old_data = load_json(DATA_FILE, {})
    history = load_json(HISTORY_FILE, {})

    if "--demo" in sys.argv:
        members_stats, history = demo()
    else:
        members = load_json(MEMBERS_FILE, [])
        if not members:
            sys.exit("members.json vide ou introuvable")
        old_by_name = {m["pseudo"]: m for m in old_data.get("members", [])}
        members_stats = []
        for mem in members:
            name = mem["pseudo"]
            print(f"→ {name}")
            entry = {"pseudo": name, "platforms": {}, "errors": {}}
            for p, (field, fn, pause) in FETCHERS.items():
                ident = mem.get(field)
                if ident in (None, ""):
                    continue
                try:
                    entry["platforms"][p] = fn(ident)
                    print(f"   {p:7} {entry['platforms'][p]['points']} pts")
                except Exception as e:
                    print(f"   {p:7} ERREUR : {e}")
                    entry["errors"][p] = str(e)[:200]
                    prev = old_by_name.get(name, {}).get("platforms", {}).get(p)
                    if prev:  # on garde la dernière valeur connue
                        entry["platforms"][p] = {**prev, "stale": True}
                time.sleep(pause)
            members_stats.append(entry)

    members_stats = compute(members_stats, history)
    history = update_history(history, members_stats) if "--demo" not in sys.argv else history

    data = {
        "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "platforms": PLATFORM_NAMES,
        "members": members_stats,
    }
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"OK : {len(members_stats)} membres écrits dans {DATA_FILE.relative_to(ROOT)}")

    if "--demo" not in sys.argv:
        notify_discord(old_data, members_stats)


if __name__ == "__main__":
    main()
