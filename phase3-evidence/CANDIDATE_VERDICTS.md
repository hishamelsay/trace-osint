# Phase 3.2 candidate verdicts

Source capture: `phase3-evidence/platform-candidates-2026-12-05T16-32-48Z.json` (40 probes, 20 candidates, captured 2026-12-05T16:32:54+00:00).

Every candidate was probed twice with one public GET: a handle known to exist and a handle that cannot exist. A platform is admitted only when the pair distinguishes, and the record for the existing handle names the requested handle. The verdict column is read from `app/collectors/platforms.py`, so this table and the catalog cannot disagree.

Admitted: **7**. Excluded: **13**. Catalog after this batch: **13** platforms. Documented exclusions: **22**.

## Summary

| Candidate | Existing probe | Absent probe | Signal | Verdict |
| --- | --- | --- | --- | --- |
| chesscom | `200` | `404` | distinguishes | admitted |
| devto | `200` | `404` | distinguishes | admitted |
| dockerhub | `200` | `404` | distinguishes | admitted |
| gitea | `200` | `404` | distinguishes | admitted |
| lichess | `200` | `404` | distinguishes | admitted |
| mastodon | `200` | `404` | distinguishes | admitted |
| mixcloud | `200` | `404` | distinguishes | admitted |
| bitbucket | `404` | `404` | no-distinction | excluded |
| bluesky | `200` | `400` | distinguishes-other | excluded |
| codeforces | `200` | `400` | distinguishes-other | excluded |
| duolingo | `200` | `200` | no-distinction | excluded |
| hackerone | `404` | `404` | no-distinction | excluded |
| lemmy | `404` | `404` | no-distinction | excluded |
| npm | `403` | `403` | blocked | excluded |
| pypi | `200` | `200` | no-distinction | excluded |
| soundcloud | `200` | `404` | distinguishes | excluded |
| stackoverflow | `200` | `200` | no-distinction | excluded |
| twitch | `401` | `401` | blocked | excluded |
| vimeo | `200` | `404` | distinguishes | excluded |
| wikipedia | `200` | `200` | no-distinction | excluded |

## Detail

### chesscom - admitted

- Signal: distinguishes (200 with a record for the existing handle, 404 for the absent one).
- Existing probe `hikaru`: status `200`, `https://api.chess.com/pub/player/hikaru`, `application/json; charset=utf-8`, body begins `{"avatar":"https://images.chesscomfiles.com/uploads/v1/user/15448422.88c010c1.200x200o.3c5619f5441e.png","player_id":154`
- Absent probe `zzqtraceprobe9f3k2`: status `404`, `https://api.chess.com/pub/player/zzqtraceprobe9f3k2`, `application/json; charset=utf-8`, body begins `{"code":0,"message":"User \"zzqtraceprobe9f3k2\" not found."}`
- Verdict: catalog entry: detection json_object, identifier username

### devto - admitted

- Signal: distinguishes (200 with a record for the existing handle, 404 for the absent one).
- Existing probe `ben`: status `200`, `https://dev.to/api/users/by_username?url=ben`, `application/json; charset=utf-8`, body begins `{"type_of":"user","id":1,"username":"ben","name":"Ben Halpern","twitter_username":"bendhalpern","github_username":"benha`
- Absent probe `zzqtraceprobe9f3k2`: status `404`, `https://dev.to/api/users/by_username?url=zzqtraceprobe9f3k2`, `application/json; charset=utf-8`, body begins `{"error":"not found","status":404}`
- Verdict: catalog entry: detection json_object, identifier username

### dockerhub - admitted

- Signal: distinguishes (200 with a record for the existing handle, 404 for the absent one).
- Existing probe `tianon`: status `200`, `https://hub.docker.com/v2/users/tianon/`, `application/json`, body begins `{"id":"22e64c4874c111e4bea40242ac11001b","uuid":"22e64c48-74c1-11e4-bea4-0242ac11001b","username":"tianon","full_name":"`
- Absent probe `zzqtraceprobe9f3k2`: status `404`, `https://hub.docker.com/v2/users/zzqtraceprobe9f3k2/`, `application/json`, body begins `{"errinfo":{"username":"zzqtraceprobe9f3k2"},"message":"User not found"}
`
- Verdict: catalog entry: detection json_object, identifier username

### gitea - admitted

- Signal: distinguishes (200 with a record for the existing handle, 404 for the absent one).
- Existing probe `gitea`: status `200`, `https://gitea.com/api/v1/users/gitea`, `application/json;charset=utf-8`, body begins `{"id":3,"login":"gitea","type":"Organization","login_name":"","source_id":0,"full_name":"","email":"3+gitea@noreply.gite`
- Absent probe `zzqtraceprobe9f3k2`: status `404`, `https://gitea.com/api/v1/users/zzqtraceprobe9f3k2`, `application/json;charset=utf-8`, body begins `{"message":"user not found","url":"https://gitea.com/api/swagger"}`
- Verdict: catalog entry: detection json_object, identifier login

### lichess - admitted

- Signal: distinguishes (200 with a record for the existing handle, 404 for the absent one).
- Existing probe `thibault`: status `200`, `https://lichess.org/api/user/thibault`, `application/json`, body begins `{"id":"thibault","username":"thibault","perfs":{"ultraBullet":{"games":3,"rating":1688,"rd":364,"prog":0,"prov":true},"b`
- Absent probe `zzqtraceprobe9f3k2`: status `404`, `https://lichess.org/api/user/zzqtraceprobe9f3k2`, `application/json`, body begins `{"error":"Not found"}`
- Verdict: catalog entry: detection json_object, identifier username

### mastodon - admitted

- Signal: distinguishes (200 with a record for the existing handle, 404 for the absent one).
- Existing probe `Gargron`: status `200`, `https://mastodon.social/api/v1/accounts/lookup?acct=Gargron`, `application/json; charset=utf-8`, body begins `{"id":"1","username":"Gargron","acct":"Gargron","display_name":"Eugen Rochko","locked":false,"bot":false,"discoverable":`
- Absent probe `zzqtraceprobe9f3k2`: status `404`, `https://mastodon.social/api/v1/accounts/lookup?acct=zzqtraceprobe9f3k2`, `application/json; charset=utf-8`, body begins `{"error":"Record not found"}`
- Verdict: catalog entry: detection json_object, identifier username

### mixcloud - admitted

- Signal: distinguishes (200 with a record for the existing handle, 404 for the absent one).
- Existing probe `bbcradio1`: status `200`, `https://api.mixcloud.com/bbcradio1/`, `text/javascript; charset=utf-8`, body begins `{
    "key": "/bbcradio1/",
    "url": "https://www.mixcloud.com/bbcradio1/",
    "name": "BBC Radio 1",
    "username":`
- Absent probe `zzqtraceprobe9f3k2`: status `404`, `https://api.mixcloud.com/zzqtraceprobe9f3k2/`, `text/javascript; charset=utf-8`, body begins `{
    "error": {
        "type": "ResourceNotFoundException",
        "message": "User does not exist."
    }
}`
- Verdict: catalog entry: detection json_object, identifier username

### bitbucket - excluded

- Signal: no-distinction (both probes answered 404, so the endpoint was not shown to distinguish).
- Existing probe `atlassian`: status `404`, `https://api.bitbucket.org/2.0/users/atlassian`, `application/json; charset=utf-8`, body begins `{"type": "error", "error": {"message": "atlassian"}}`
- Absent probe `zzqtraceprobe9f3k2`: status `404`, `https://api.bitbucket.org/2.0/users/zzqtraceprobe9f3k2`, `application/json; charset=utf-8`, body begins `{"type": "error", "error": {"message": "zzqtraceprobe9f3k2"}}`
- Verdict: The users endpoint answered 404 for both probes (observed 2026-12-05): the known account probe did not resolve either, so the endpoint is unverified rather than negative. Re-probe with a confirmed account before admitting.

### bluesky - excluded

- Signal: distinguishes-other (200 for the existing handle, 400 for the absent one).
- Existing probe `bsky.app`: status `200`, `https://public.api.bsky.app/xrpc/com.atproto.identity.resolveHandle?handle=bsky.app`, `application/json; charset=utf-8`, body begins `{"did":"did:plc:z72i7hdynmk6r22z27h6tvur"}`
- Absent probe `zzqtraceprobe9f3k2`: status `400`, `https://public.api.bsky.app/xrpc/com.atproto.identity.resolveHandle?handle=zzqtraceprobe9f3k2`, `application/json; charset=utf-8`, body begins `{"error":"InvalidRequest","message":"Invalid com.atproto.identity.resolveHandle params: Invalid handle (got \"zzqtracepr`
- Verdict: The handle resolution endpoint answers HTTP 400 InvalidRequest for an absent handle (observed 2026-12-05) and returns a DID rather than the requested handle, so neither the absence nor the match is clean.

### codeforces - excluded

- Signal: distinguishes-other (200 for the existing handle, 400 for the absent one).
- Existing probe `tourist`: status `200`, `https://codeforces.com/api/user.info?handles=tourist`, `application/json;charset=UTF-8`, body begins `{"status":"OK","result":[{"lastName":"Korotkevich","country":"Belarus","lastOnlineTimeSeconds":1796407488,"city":"Gomel"`
- Absent probe `zzqtraceprobe9f3k2`: status `400`, `https://codeforces.com/api/user.info?handles=zzqtraceprobe9f3k2`, `application/json;charset=UTF-8`, body begins `{"status":"FAILED","comment":"handles: User with handle zzqtraceprobe9f3k2 not found"}`
- Verdict: Ambiguous absence: an absent handle is answered with HTTP 400 and status FAILED, not a 404 or an empty record (observed 2026-12-05), so absence cannot be separated from a malformed request.

### duolingo - excluded

- Signal: no-distinction (both probes answered 200: the status is not an existence signal).
- Existing probe `LuisvonAhn`: status `200`, `https://www.duolingo.com/2017-06-30/users?username=LuisvonAhn`, `application/json`, body begins `{"users":[{"id":623077017,"acquisitionSurveyReason":"none","resurrectedAcquisitionSurveyReason":"none","bio":"","courses`
- Absent probe `zzqtraceprobe9f3k2`: status `200`, `https://www.duolingo.com/2017-06-30/users?username=zzqtraceprobe9f3k2`, `application/json`, body begins `{"users":[]}`
- Verdict: The account list is nested under 'users' and absence is an empty list inside a 200 response (observed 2026-12-05). The interpreter reads a top-level record list, so this needs a shape change that was not made in this batch.

### hackerone - excluded

- Signal: no-distinction (both probes answered 404, so the endpoint was not shown to distinguish).
- Existing probe `yaworsk`: status `404`, `https://hackerone.com/yaworsk.json`, `application/json; charset=UTF-8`, body begins `{"status":404,"error":"Not Found"}`
- Absent probe `zzqtraceprobe9f3k2`: status `404`, `https://hackerone.com/zzqtraceprobe9f3k2.json`, `application/json; charset=UTF-8`, body begins `{"status":404,"error":"Not Found"}`
- Verdict: The profile endpoint answered 404 for both an existing and an absent handle (observed 2026-12-05); it could not be shown to distinguish the two, so it is not registered.

### lemmy - excluded

- Signal: no-distinction (both probes answered 404, so the endpoint was not shown to distinguish).
- Existing probe `dessalines`: status `404`, `https://lemmy.world/api/v3/user?username=dessalines`, `application/json`, body begins `{"error":"couldnt_find_person"}`
- Absent probe `zzqtraceprobe9f3k2`: status `404`, `https://lemmy.world/api/v3/user?username=zzqtraceprobe9f3k2`, `application/json`, body begins `{"error":"couldnt_find_person"}`
- Verdict: The person endpoint answered 404 'couldnt_find_person' for both probes (observed 2026-12-05); no distinction between existing and absent was shown.

### npm - excluded

- Signal: blocked (both probes answered 403/403: the endpoint refuses a plain client).
- Existing probe `sindresorhus`: status `403`, `https://www.npmjs.com/~sindresorhus`, `text/html; charset=UTF-8`, body begins `<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title><meta http-equiv="Content-Type" content="text/htm`
- Absent probe `zzqtraceprobe9f3k2`: status `403`, `https://www.npmjs.com/~zzqtraceprobe9f3k2`, `text/html; charset=UTF-8`, body begins `<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title><meta http-equiv="Content-Type" content="text/htm`
- Verdict: Blocked: the registry answered 403 with a Cloudflare 'Just a moment...' challenge page for both the existing and the absent handle (observed 2026-12-05), so no existence signal is available without defeating a bot challenge.

### pypi - excluded

- Signal: no-distinction (both probes answered 200: the status is not an existence signal).
- Existing probe `dstufft`: status `200`, `https://pypi.org/user/dstufft/`, `text/html; charset=utf-8`, body begins `<!DOCTYPE html>
<html lang="en">
  <head>
    <meta
      http-equiv="Content-Security-Policy"
      content="default-sr`
- Absent probe `zzqtraceprobe9f3k2`: status `200`, `https://pypi.org/user/zzqtraceprobe9f3k2/`, `text/html; charset=utf-8`, body begins `<!DOCTYPE html>
<html lang="en">
  <head>
    <meta
      http-equiv="Content-Security-Policy"
      content="default-sr`
- Verdict: The project page answered 200 with the same HTML shell for both probes (observed 2026-12-05), so the response is not an existence signal.

### soundcloud - excluded

- Signal: distinguishes (200 with a record for the existing handle, 404 for the absent one).
- Existing probe `deadmau5`: status `200`, `https://soundcloud.com/deadmau5`, `text/html`, body begins `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="theme-color" content="#333">
<link rel="dns-p`
- Absent probe `zzqtraceprobe9f3k2`: status `404`, `https://soundcloud.com/zzqtraceprobe9f3k2`, `text/html`, body begins `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="theme-color" content="#333">
<link rel="dns-p`
- Verdict: The profile page does distinguish (200 for an existing handle, 404 for an absent one, observed 2026-12-05), but only as an HTML application shell. A page-level hit is an unverified indicator, not an account record, and the catalog admits no indicator-only source yet.

### stackoverflow - excluded

- Signal: no-distinction (both probes answered 200: the status is not an existence signal).
- Existing probe `jon-skeet`: status `200`, `https://api.stackexchange.com/2.3/users?inname=jon-skeet&site=stackoverflow`, `application/json; charset=utf-8`, body begins `{"items":[{"badge_counts":{"bronze":0,"silver":0,"gold":0},"account_id":11356718,"is_employee":false,"last_access_date":`
- Absent probe `zzqtraceprobe9f3k2`: status `200`, `https://api.stackexchange.com/2.3/users?inname=zzqtraceprobe9f3k2&site=stackoverflow`, `application/json; charset=utf-8`, body begins `{"items":[],"has_more":false,"quota_max":300,"quota_remaining":299}`
- Verdict: The users endpoint answers 200 with an empty items list for an absent handle (a clean absence), but the record carries a display name and the endpoint is a fuzzy search, so a returned name cannot be compared to the requested handle.

### twitch - excluded

- Signal: blocked (both probes answered 401/401: the endpoint refuses a plain client).
- Existing probe `shroud`: status `401`, `https://api.twitch.tv/helix/users?login=shroud`, `application/json; charset=utf-8`, body begins `{"error":"Unauthorized","status":401,"message":"OAuth token is missing"}`
- Absent probe `zzqtraceprobe9f3k2`: status `401`, `https://api.twitch.tv/helix/users?login=zzqtraceprobe9f3k2`, `application/json; charset=utf-8`, body begins `{"error":"Unauthorized","status":401,"message":"OAuth token is missing"}`
- Verdict: Authentication required: the public users endpoint answered 401 'OAuth token is missing' for both probes (observed 2026-12-05). The catalog admits no source that needs a key.

### vimeo - excluded

- Signal: distinguishes (200 with a record for the existing handle, 404 for the absent one).
- Existing probe `staff`: status `200`, `https://vimeo.com/api/v2/staff/info.json`, `application/json`, body begins `{"id":152184,"display_name":"Vimeo","created_on":"2007-01-18 11:40:11","is_staff":"0","is_plus":"0","is_pro":"0","locati`
- Absent probe `zzqtraceprobe9f3k2`: status `404`, `https://vimeo.com/api/v2/zzqtraceprobe9f3k2/info.json`, `text/html; charset=UTF-8`, body begins `Zzqtraceprobe9f3k2 not found.`
- Verdict: The user endpoint answers 404 for an absent handle, but the record it returns for an existing one carries a numeric id and a display name and no field equal to the requested handle (observed 2026-12-05), so a returned record cannot be compared to the handle.

### wikipedia - excluded

- Signal: no-distinction (both probes answered 200: the status is not an existence signal).
- Existing probe `Jimbo_Wales`: status `200`, `https://en.wikipedia.org/w/api.php?action=query&list=users&ususers=Jimbo_Wales&format=json`, `application/json; charset=utf-8`, body begins `{"batchcomplete":"","query":{"users":[{"userid":24,"name":"Jimbo Wales"}]}}`
- Absent probe `zzqtraceprobe9f3k2`: status `200`, `https://en.wikipedia.org/w/api.php?action=query&list=users&ususers=zzqtraceprobe9f3k2&format=json`, `application/json; charset=utf-8`, body begins `{"batchcomplete":"","query":{"users":[{"name":"Zzqtraceprobe9f3k2","missing":""}]}}`
- Verdict: The users API normalises the handle (underscores become spaces) and marks absence with a 'missing' key inside a 200 response (observed 2026-12-05), so neither an exact match nor a documented 404 exists.

