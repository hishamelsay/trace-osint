"""Phase 0 probe: concurrent aiohttp requests + evidence that status codes alone are ambiguous."""
import asyncio, json, time, aiohttp, random, string

PLATFORMS = [
    ("GitHub",     "https://github.com/{u}"),
    ("GitLab",     "https://gitlab.com/{u}"),
    ("Reddit",     "https://www.reddit.com/user/{u}"),
    ("Instagram",  "https://www.instagram.com/{u}/"),
    ("Pinterest",  "https://www.pinterest.com/{u}/"),
    ("Medium",     "https://medium.com/@{u}"),
    ("TikTok",     "https://www.tiktok.com/@{u}"),
    ("Twitch",     "https://www.twitch.tv/{u}"),
    ("SoundCloud", "https://soundcloud.com/{u}"),
    ("YouTube",    "https://www.youtube.com/@{u}"),
]
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"

async def check(session, sem, name, tpl, user):
    url = tpl.format(u=user)
    t = time.time()
    async with sem:
        try:
            async with session.get(url, allow_redirects=True, timeout=aiohttp.ClientTimeout(total=12)) as r:
                body = await r.text(errors="ignore")
                return {
                    "platform": name, "user": user, "status": r.status,
                    "final_url": str(r.url), "bytes": len(body),
                    "markers": {
                        "login_wall": ("login" in body.lower() and "password" in body.lower()),
                        "not_found_phrase": any(p in body.lower() for p in ("page not found", "user not found", "couldn't find", "doesn't exist")),
                        "has_user_token": user.lower() in body.lower(),
                    },
                    "seconds": round(time.time() - t, 2),
                }
        except Exception as e:
            return {"platform": name, "user": user, "status": None, "error": type(e).__name__,
                    "detail": str(e)[:160], "seconds": round(time.time() - t, 2)}

async def main():
    users = ["torvalds", "zzq" + "".join(random.choices(string.ascii_lowercase, k=14))]
    sem = asyncio.Semaphore(10)
    conn = aiohttp.TCPConnector(limit=20, ssl=False)
    t0 = time.time()
    async with aiohttp.ClientSession(connector=conn, headers={"User-Agent": UA}) as s:
        results = await asyncio.gather(*[check(s, sem, n, tpl, u) for u in users for n, tpl in PLATFORMS])
    print(json.dumps({"total_requests": len(results), "wall_seconds": round(time.time()-t0, 2),
                      "results": results}, indent=2))

asyncio.run(main())
