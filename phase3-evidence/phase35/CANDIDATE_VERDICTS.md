# Wave-2 candidate verdicts

Derived by `scripts/build_wave_verdicts.py` from the merged probes in
`candidates.json` - the packs' own labels are not copied, the tier is computed
from the recorded bodies.

- probed: 62
- tier A: 19 (11 new)
- tier B: 11 (11 new)
- tier C: 6 (6 new)
- excluded: 26

## Admitted tiers

| platform | tier | in catalog | note |
| --- | --- | --- | --- |
| bitbucket | A | new | the absent body is a pinnable JSON shape and the bogus route differs |
| bluesky | A | new | the absent body is a pinnable JSON shape and the bogus route differs |
| chess.com | A | yes | the absent body is a pinnable JSON shape and the bogus route differs |
| codeforces | A | new | the absent body is a pinnable JSON shape and the bogus route differs |
| codewars | A | new | the absent body is a pinnable JSON shape and the bogus route differs |
| dailymotion | A | new | the absent body is a pinnable JSON shape and the bogus route differs |
| devto | A | yes | the absent body is a pinnable JSON shape and the bogus route differs |
| dockerhub | A | yes | the absent body is a pinnable JSON shape and the bogus route differs |
| gitee | A | new | the absent body is a pinnable JSON shape and the bogus route differs |
| gitlab | A | yes | the absent body is a pinnable JSON shape and the bogus route differs |
| huggingface | A | new | the absent body is a pinnable JSON shape and the bogus route differs |
| keybase | A | yes | the absent body is a pinnable JSON shape and the bogus route differs |
| lichess | A | yes | the absent body is a pinnable JSON shape and the bogus route differs |
| mastodon.social | A | yes | the absent body is a pinnable JSON shape and the bogus route differs |
| mixcloud | A | yes | the absent body is a pinnable JSON shape and the bogus route differs |
| rubygems | A | new | the absent body is a pinnable JSON shape and the bogus route differs |
| serverfault | A | new | the absent body is a pinnable JSON shape and the bogus route differs; keyed by a numeric id, not a handle |
| stackoverflow | A | new | the absent body is a pinnable JSON shape and the bogus route differs; keyed by a numeric id, not a handle |
| superuser | A | new | the absent body is a pinnable JSON shape and the bogus route differs; keyed by a numeric id, not a handle |
| flickr | B | new | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| itch.io | B | new | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| kaggle | B | new | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| packagist | B | new | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| soundcloud | B | new | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| sourceforge | B | new | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| spotify | B | new | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| tumblr | B | new | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| vimeo | B | new | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| write.as | B | new | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| youtube | B | new | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| crates.io | C | new | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL |
| deviantart | C | new | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL |
| dribbble | C | new | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL |
| exercism | C | new | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL |
| goodreads | C | new | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL |
| hackerrank | C | new | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL |

## Excluded, with the observed response

| platform | observed absent response | why it cannot be used |
| --- | --- | --- |
| bandcamp | 200 text/html; charset=utf-8 | HTTP 200 JS 'Client Challenge' page for both handles |
| behance | 403 text/html; charset=utf-8 | HTTP 403 bot wall for both |
| boardgamegeek | 401 text/plain | HTTP 401 for both: XML API now requires a token (auth, out of scope) |
| codepen | 403 text/html; charset=UTF-8 | both 403 Cloudflare 'Just a moment' challenge; not attempted around |
| discord | 401 application/json | HTTP 401 for both: no unauthenticated public profile endpoint (user lookup requires a token) |
| glitch | None no content type | api.glitch.com did not resolve (DNS error) from the probe host |
| jsfiddle | 404 text/html; charset=UTF-8 | probe pair gave 404 HTML for both zalun and oskarkrawczyk (no existing confirmed); one follow-up curl on a known handle returned a Cloudflare challenge |
| lastfm | 406 text/html; charset=utf-8 | HTTP 406 'Rate Limited' page for both |
| launchpad | 404 text/plain;charset=utf-8 | no clean pair: both 404 text/plain with a server-object message for existing (~ubuntu, ~mark-shuttleworth) and absent |
| leetcode | 403 text/html; charset=UTF-8 | both 403 Cloudflare 'Just a moment' challenge; not attempted around |
| letterboxd | 403 text/html; charset=UTF-8 | HTTP 403 Cloudflare 'Just a moment...' for both |
| medium | 403 text/html; charset=UTF-8 | HTTP 403 Cloudflare 'Just a moment...' for both |
| nexusmods | 403 text/html; charset=UTF-8 | HTTP 403 Cloudflare 'Just a moment...' for both |
| npm | 401 application/json | both 401 {"ok":false}; registry user endpoint requires auth |
| odysee | 200 text/html; charset=utf-8 | HTTP 200 identical SPA shell for both |
| pinterest | 200 text/html; charset=utf-8 | HTTP 200 identical SPA shell for both within the 2000-byte snippet |
| pypi | 200 text/html; charset=utf-8 | both 200 text/html JS 'Client Challenge' page; challenge, not attempted around |
| replit | 404 no content type | no clean pair: /@amasad and /data/profiles/amasad both gave 404 for existing and absent (identical bodies for the first) |
| roblox | 404 text/html; charset=utf-8 | the only signal is a page title or a redirect; that is not an existence signal |
| rumble | 403 text/html; charset=UTF-8 | HTTP 403 Cloudflare 'Just a moment...' for both |
| steam | 200 text/html; charset=UTF-8 | the only signal is a page title or a redirect; that is not an existence signal |
| substack | 200 text/html; charset=utf-8 | the only signal is a page title or a redirect; that is not an existence signal |
| telegram | 200 text/html; charset=utf-8 | the only signal is a page title or a redirect; that is not an existence signal |
| threads | 200 text/html; charset="utf-8" | the only signal is a page title or a redirect; that is not an existence signal |
| trakt | 200 text/html | HTTP 200 for both, both redirect to app.trakt.tv/profile/{handle}; SPA shell |
| twitch | 200 text/html | HTTP 200 client-rendered shell for both; only <title> varies ('Twitch - Twitch' vs 'Twitch'), not trustworthy |
