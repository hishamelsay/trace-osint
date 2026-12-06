# Candidate captures for the six well-known platforms (2026-12-07)

Every pair below was measured on 2026-12-07 from a hosting-provider egress address,
one request each, no retry, with a browser User-Agent where the endpoint needs one.
An existing handle and a handle that cannot exist were asked in the same session, so
the pair is comparable. Nothing here is admitted to the catalog yet: three of the six
answer in a shape this collector cannot read without guessing, and a guessed shape is
how a scan reports a false absence.

| platform | request | existing | impossible | reads |
|---|---|---|---|---|
| X | `GET https://api.x.com/i/users/username_available.json?username=<handle>` | `elonmusk` → `{"valid":false,"reason":"taken"}` | `zzq9x4k2m7p1` → `{"valid":true,"reason":"available"}` | the **`reason`** word, never `valid`: `jack` answers `{"valid":false,"reason":"invalid_username","msg":"Username is too short"}` and `zzq9x4k2m7p1v8t3w6y0` answers `"too long"`, so `valid:false` alone would read an invalid handle as taken |
| YouTube | `GET https://www.youtube.com/@<handle>` | `github`, `nasa` → 200 | `zzq9x4k2m7p1v8t3w6y0` → 404 | the status, which is `html_status` and already supported |
| TikTok | `GET https://www.tiktok.com/oembed?url=https://www.tiktok.com/@<handle>` | `nasa` → 200 with the author record | `zzq9x4k2m7p1v8t3w6y0` → 400 | the status; lower confidence, because 400 is a generic message |
| Telegram | `GET https://t.me/<handle>` | `telegram` → 200 with a `tgme_page_title` block | `zzq9x4k2m7p1v8t3w6y0` → 200 with no such block | the presence of the title block, not the status: both answer 200 |
| Discord | `POST https://discord.com/api/v9/unique-username/username-attempt-unauthed` `{"username":"<handle>"}` | (needs a live handle of valid length) | `zzq9x4k2m7p1v8t3w6y0` → `{"taken":false}` | the `taken` boolean; the endpoint answers `{"message":"Invalid Form Body","code":50035,...}` for a reserved word, so a non-boolean answer must stay unknown |
| LinkedIn | `GET https://www.linkedin.com/in/<handle>` | `williamhgates` → 200 | `zzq9x4k2m7p1v8t3w6y0` → 999 | nothing reliable: 999 is the block code, so a missing handle and a blocked request look the same. Only "found" can be claimed; never "not found" |

## What has to exist before these are admitted

* **X** answers with a status *word* (`reason`), and this collector reads
  `status_path` only when the value is an integer. A string-status shape has to be
  added, with its own present/absent values and its own verification signals, and it
  has to treat every other word (`invalid_username`) as unknown.
* **Discord** answers with a boolean field (`taken`), and needs a POST body. The
  collector fetches GET only today, so a body-carrying request is a new capability.
* **Telegram** answers 200 both ways and differs by an HTML block. The existing
  absence shapes read JSON (`absent_body_fields`) or the status; an HTML marker shape
  is new.
* **YouTube** and **TikTok** are expressible with the existing `html_status` shape
  (absent statuses 404 and 400).
* **LinkedIn** cannot produce a verified negative at all; if it is added it may only
  ever record "found / unconfirmed".

Adding any of them moves the catalog numbers on the home page, the statistics page
and the history header, which all read the same function; the cross-check test that
compares the three has to pass with the new count.
