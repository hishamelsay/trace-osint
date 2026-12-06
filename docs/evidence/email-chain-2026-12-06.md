# Email chain capture, 2026-12-06

Unauthenticated GETs to https://api.gravatar.com/v3/profiles/{sha256(lowercased address)}.

| Address (public, owner-published) | Status | Body |
| --- | --- | --- |
| m@mullenweg.com | 200 | profile record, `hash` echoes the request, 4 visible linked accounts (wordpress, twitter, linkedin, flickr) |
| matt@automattic.com | 404 | `{"error":"Profile not found"}` |
| zzq9x7k2m4p8w1n3v6b5r0@example.org (impossible) | 404 | `{"error":"Profile not found"}` |

Headers: `x-ratelimit-limit: 100` unauthenticated, `x-ratelimit-remaining` counts down per call.

Reading: a 404 occurs both for an address that may well have a Gravatar account under
another address and for one that does not exist, so a 404 is UNKNOWN, never NOT_FOUND.
Only a 200 echoing the hash is a FOUND record.

Policy: https://docs.gravatar.com/rest/api-data-specifications/ (free API, documented
rate limits, avatar endpoint not counted).
