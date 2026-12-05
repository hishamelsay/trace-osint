# Wave-2 candidate verdicts

Derived by `scripts/build_wave_verdicts.py` from the merged probes in
`candidates.json` - the packs' own labels are not copied, the tier is computed
from the recorded bodies.

The route control is the one the rule states - the existing path plus a bogus
segment, query dropped - for every platform where it was re-captured, because the
recorded pack probes renamed a path segment instead of appending one, which answers
whether the endpoint is registered rather than whether the absence answer belongs to
the account. `route-probes.json` records those re-captures beside a fresh absent
answer, and each row below says which construction its control used.

A tier-A platform also has to show that its existing record names the identifier
that was probed, because that is what ties the pinned absent shape to an account.
The check reads the full existing body from `existing-bodies.json`, re-captured
on 2026-12-05: the snippets in `candidates.json` stop at 2000 bytes, which is not
always enough to reach the field that names the account.

- probed: 62
- tier A: 17 (9 new)
- tier B: 9 (9 new)
- tier C: 9 (9 new)
- excluded: 27

## Admitted tiers

| platform | tier | in catalog | identifier the probe asked about | note |
| --- | --- | --- | --- | --- |
| bluesky | A | new | bsky.app - $.handle = 'bsky.app' (identifier read from ?actor=) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.handle = 'bsky.app' (identifier read from ?actor=) |
| chess.com | A | yes | hikaru - $.username = 'hikaru' (identifier read from /player/) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.username = 'hikaru' (identifier read from /player/) |
| codeforces | A | new | tourist - $.result[0].handle = 'tourist' (identifier read from ?handles=) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.result[0].handle = 'tourist' (identifier read from ?handles=) |
| dailymotion | A | new | dailymotion - $.screenname = 'dailymotion' (identifier read from /user/) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.screenname = 'dailymotion' (identifier read from /user/) |
| devto | A | yes | ben - $.username = 'ben' (identifier read from ?url=) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.username = 'ben' (identifier read from ?url=) |
| dockerhub | A | yes | jfrazelle - $.username = 'jfrazelle' (identifier read from /users/) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.username = 'jfrazelle' (identifier read from /users/) |
| gitee | A | new | ld - $.login = 'ld' (identifier read from /users/) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.login = 'ld' (identifier read from /users/) |
| gitlab | A | yes | gitlab-bot - $[0].username = 'gitlab-bot' (identifier read from ?username=) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $[0].username = 'gitlab-bot' (identifier read from ?username=) |
| huggingface | A | new | julien-c - $.user = 'julien-c' (identifier read from /users/) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.user = 'julien-c' (identifier read from /users/) |
| keybase | A | yes | chris - $.them[0].basics.username = 'chris' (identifier read from ?usernames=) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.them[0].basics.username = 'chris' (identifier read from ?usernames=) |
| lichess | A | yes | thibault - $.id = 'thibault' (identifier read from /user/) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.id = 'thibault' (identifier read from /user/) |
| mastodon.social | A | yes | Gargron - $.username = 'Gargron' (identifier read from ?acct=) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.username = 'Gargron' (identifier read from ?acct=) |
| mixcloud | A | yes | NTSRadio - $.username = 'NTSRadio' (identifier read from last path segment) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.username = 'NTSRadio' (identifier read from last path segment) |
| rubygems | A | new | dhh - $.handle = 'dhh' (identifier read from /profiles/) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.handle = 'dhh' (identifier read from /profiles/) |
| serverfault | A | new | 3 - $.items[0].account_id = '3' (identifier read from /users/) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.items[0].account_id = '3' (identifier read from /users/); keyed by a numeric id, not a handle |
| stackoverflow | A | new | 22656 - $.items[0].user_id = '22656' (identifier read from /users/) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.items[0].user_id = '22656' (identifier read from /users/); keyed by a numeric id, not a handle |
| superuser | A | new | 3 - $.items[0].account_id = '3' (identifier read from /users/) | the absent body is a pinnable JSON shape, the bogus route differs, and the existing record names the identifier at $.items[0].account_id = '3' (identifier read from /users/); keyed by a numeric id, not a handle |
| flickr | B | new | flickr - not applicable: this tier does not claim a named record | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| itch.io | B | new | none read - not applicable: this tier does not claim a named record | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| soundcloud | B | new | soundcloud - not applicable: this tier does not claim a named record | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| sourceforge | B | new | beuc - not applicable: this tier does not claim a named record | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| spotify | B | new | spotify - not applicable: this tier does not claim a named record | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| tumblr | B | new | none read - not applicable: this tier does not claim a named record | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| vimeo | B | new | staff - not applicable: this tier does not claim a named record | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| write.as | B | new | matt - not applicable: this tier does not claim a named record | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| youtube | B | new | @YouTube - not applicable: this tier does not claim a named record | the platform distinguishes by status but the absent body is HTML with no stable JSON shape, and the bogus route differs; the absence is an indicator |
| codewars | C | new | jhoffner - not applicable: this tier does not claim a named record | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL (re-captured with the documented construction: the existing path plus 'zz-no-such-route-48129', query dropped (route-probes.json)) |
| crates.io | C | new | carols10cents - not applicable: this tier does not claim a named record | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL (re-captured with the documented construction: the existing path plus 'zz-no-such-route-48129', query dropped (route-probes.json)) |
| deviantart | C | new | spyed - not applicable: this tier does not claim a named record | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL (the pack's probe, which renamed a path segment instead of appending one) |
| dribbble | C | new | dribbble - not applicable: this tier does not claim a named record | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL (the pack's probe, which renamed a path segment instead of appending one) |
| exercism | C | new | iHiD - not applicable: this tier does not claim a named record | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL (re-captured with the documented construction: the existing path plus 'zz-no-such-route-48129', query dropped (route-probes.json)) |
| goodreads | C | new | show - not applicable: this tier does not claim a named record | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL (re-captured with the documented construction: the existing path plus 'zz-no-such-route-48129', query dropped (route-probes.json)) |
| hackerrank | C | new | profile - not applicable: this tier does not claim a named record | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL (re-captured with the documented construction: the existing path plus 'zz-no-such-route-48129', query dropped (route-probes.json)) |
| kaggle | C | new | jhoward - not applicable: this tier does not claim a named record | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL (re-captured with the documented construction: the existing path plus 'zz-no-such-route-48129', query dropped (route-probes.json)) |
| packagist | C | new | fabpot - not applicable: this tier does not claim a named record | a bogus route under the same API prefix answers the same body as a missing account, so the shape cannot tell an absence from a wrong URL (re-captured with the documented construction: the existing path plus 'zz-no-such-route-48129', query dropped (route-probes.json)) |

## Earlier objections, and whether wave 2 answered them

- **codeforces** (A): Phase 3.2 held this because an absent handle is answered with HTTP 400 and status FAILED, so absence could not be separated from a malformed request. Wave 2 answers it: the 400 body carries $.comment = 'handles: User with handle <handle> not found', which names the handle that was asked about and is not the comment a malformed request gets. The detection rests on that comment string, so any other 400 answer is UNKNOWN, never an absence.
- **bitbucket** (excluded): Phase 3.2 held this because the known-account probe did not resolve, leaving the endpoint unverified. Wave 2 verified the workspaces endpoint, which answers about workspace slugs, not about user accounts; the users endpoint answers 404 with only the identifier echoed for both a real slug and an absent one, so no positive control was available for a username (captured 2026-12-05). The objection is not answered: the class change had no evidence behind it, so the platform is held.


## Excluded, with the observed response

| platform | observed absent response | why it cannot be used |
| --- | --- | --- |
| bandcamp | 200 text/html; charset=utf-8 | HTTP 200 JS 'Client Challenge' page for both handles |
| behance | 403 text/html; charset=utf-8 | HTTP 403 bot wall for both |
| bitbucket | 404 application/json; charset=utf-8 | Phase 3.2 held this because the known-account probe did not resolve, leaving the endpoint unverified. Wave 2 verified the workspaces endpoint, which answers about workspace slugs, not about user accounts; the users endpoint answers 404 with only the identifier echoed for both a real slug and an absent one, so no positive control was available for a username (captured 2026-12-05). The objection is not answered: the class change had no evidence behind it, so the platform is held. |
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
