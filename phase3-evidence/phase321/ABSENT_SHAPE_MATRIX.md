# A 404 after Phase 3.2.1: what each platform produces

Two columns per platform: the response the capture recorded for an absent handle, and a 404 that is not the platform's shape (an nginx-style proxy page). Before Phase 3.2.1 both columns were `NOT_FOUND`, verified, confidence 0.9.

| Platform | Enabled | Documented 404 shape | Recorded absent response | Foreign 404 |
| --- | --- | --- | --- | --- |
| github | yes | yes | `NOT_FOUND` verified 0.9 | `UNKNOWN` inconclusive  (absent_shape_unverified) |
| gitlab | yes | no | `NOT_FOUND` verified 0.9 | `UNKNOWN` inconclusive  (absent_shape_unverified) |
| codeberg | yes | yes | `NOT_FOUND` verified 0.9 | `UNKNOWN` inconclusive  (absent_shape_unverified) |
| reddit | no | yes | `RATE_LIMITED` inconclusive  | `UNKNOWN` inconclusive  (absent_shape_unverified) |
| hackernews | yes | no | `NOT_FOUND` verified 0.9 | `UNKNOWN` inconclusive  (absent_shape_unverified) |
| keybase | yes | no | `NOT_FOUND` verified 0.9 | `UNKNOWN` inconclusive  (absent_shape_unverified) |
| devto | yes | yes | `NOT_FOUND` verified 0.9 | `UNKNOWN` inconclusive  (absent_shape_unverified) |
| dockerhub | yes | yes | `NOT_FOUND` verified 0.9 | `UNKNOWN` inconclusive  (absent_shape_unverified) |
| mastodon | yes | yes | `NOT_FOUND` verified 0.9 | `UNKNOWN` inconclusive  (absent_shape_unverified) |
| chesscom | yes | yes | `NOT_FOUND` verified 0.9 | `UNKNOWN` inconclusive  (absent_shape_unverified) |
| lichess | yes | yes | `NOT_FOUND` verified 0.9 | `UNKNOWN` inconclusive  (absent_shape_unverified) |
| mixcloud | yes | yes | `NOT_FOUND` verified 0.9 | `UNKNOWN` inconclusive  (absent_shape_unverified) |
| gitea | yes | yes | `NOT_FOUND` verified 0.9 | `UNKNOWN` inconclusive  (absent_shape_unverified) |

Reading the table:

* a platform with a documented 404 shape still records a verified negative finding for its own absent response, at the same 0.9 evidence score;
* the foreign 404 is `UNKNOWN` with `absent_shape_unverified` for every platform, where it used to be a verified `NOT_FOUND`;
* a platform whose absence is not a 404 (gitlab, hackernews, keybase) is unaffected: its recorded absence is still a verified negative finding.

