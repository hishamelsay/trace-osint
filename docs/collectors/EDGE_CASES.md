# Per-platform edge cases (Phase 3.2)

Every platform answers in its own shape, and each shape has its own way of
looking like an answer when it is not one. This document is the written list
that Phase 3.1 acceptance criterion 3 asks for: for each platform, the cases its
own rules create, what the collector does with each, and the test that covers it.

Two rules sit above every list:

1. **A hit requires the platform's own record to name the handle.** Nothing else
   is ever read as a hit: not a redirect, not an error page, not a challenge, not
   a body that merely mentions the string.
2. **An absence requires a documented absence signal.** A shape the collector
   does not recognise is `UNKNOWN` plus a warning, never a negative finding.

The shapes below come from the live capture in
`phase3-evidence/platform-probes-2026-12-05T16-15-09Z.json`, diffed against the
Phase 3.0 capture in `phase3-evidence/CAPTURE_DIFF.md` (0 drifted probes).

Test files: `tests/test_collector_edge_cases.py` (the lists below),
`tests/test_collector_errors.py` (failure classification),
`tests/test_collector_evidence.py` (evidence rules),
`tests/test_collector_properties.py` (the generated sweep).

---

## github - `json_object`, identifier `login`

| Edge case | What the collector does | Test |
| --- | --- | --- |
| Record names the handle | `FOUND`, verified, confidence 0.95 | `test_every_platform_has_the_required_fixture[github-existing]` |
| Case differs (`Alice` vs `alice`) | `FOUND`: the platform treats logins case-insensitively | `test_github_match_is_case_insensitive` |
| Record names a different login | `UNKNOWN` `unexpected_identifier`; `detail` records that the identifier did not match and whether it was handle-shaped, and the returned text itself is not stored or repeated | `test_every_platform_has_the_required_fixture[github-renamed]`, `test_renamed_account_is_not_a_match` |
| `type: "Organization"` | `FOUND`; the type is kept as `detail.account_type`, and only because it is a token from a fixed vocabulary (`user`, `organization`, `bot`) | `test_github_records_the_account_type` |
| Hyphen inside the login | accepted by the handle pattern | `test_github_hyphen_rule[al-ice-True]` |
| Hyphen at either edge | rejected before any request is sent | `test_github_hyphen_rule[-alice-False]` |
| A reserved-looking name (`settings`) | no special case: the platform's own answer stands | `test_github_reserved_name_is_answered_by_the_platform` |
| `404` in the platform's own absent shape | `NOT_FOUND`, verified, confidence 0.9, "at the time of the check" | `test_404_is_a_verified_absence` |
| `200` without `login` | `UNKNOWN` `missing_identifier` + a warning | `test_identifier_shape_change_is_unknown_and_warns` |
| `login` is not text | `UNKNOWN` `identifier_type`, never compared | `test_each_failure_mode_gets_its_own_class_and_state[identifier-type]` |
| HTML body with `200` | `UNKNOWN` `not_json`, body never quoted | `test_each_failure_mode_gets_its_own_class_and_state[not-json]` |

## gitlab - `json_array`, identifier `username`

| Edge case | What the collector does | Test |
| --- | --- | --- |
| One record naming the handle | `FOUND` | `test_every_platform_has_the_required_fixture[gitlab-existing]` |
| Empty list | `NOT_FOUND`: the documented absence signal | `test_200_absence_bodies_are_verified_absences[gitlab]` |
| A different user whose username contains the handle (`alice2`) | `UNKNOWN` `unexpected_identifier`, never a hit | `test_gitlab_partial_match_is_never_a_hit` |
| The match is not the first record | `FOUND`; every record is searched, and `detail.records_searched` says how many | `test_gitlab_searches_every_record` |
| Records without `username` | `UNKNOWN` `missing_identifier` + a warning | `test_gitlab_record_without_a_username_is_inconclusive` |
| Object where a list is documented | `UNKNOWN` `shape_mismatch` | `test_every_platform_has_the_required_fixture[gitlab-wrong_shape]` |

## codeberg - `json_object`, identifier `login`

| Edge case | What the collector does | Test |
| --- | --- | --- |
| Record names the handle | `FOUND` | `test_every_platform_has_the_required_fixture[codeberg-existing]` |
| `404` carrying Gitea's error body | `NOT_FOUND`: the status is the answer, the body is not read as a record | `test_codeberg_404_body_is_not_read_as_a_record` |
| The same error body with `200` | `UNKNOWN` `missing_identifier`, never an absence | `test_codeberg_error_body_with_200_is_inconclusive` |
| A `404` for a reserved instance path | `NOT_FOUND`, bounded to the moment of the check | `test_404_is_a_verified_absence` |

## hackernews - `json_null_field`, identifier `id`

| Edge case | What the collector does | Test |
| --- | --- | --- |
| Record names the handle | `FOUND` | `test_every_platform_has_the_required_fixture[hackernews-existing]` |
| `null` body | `NOT_FOUND`: the documented absence signal | `test_200_absence_bodies_are_verified_absences[hackernews]` |
| `{}` | `UNKNOWN` `missing_identifier`: an empty object is not the documented null | `test_hackernews_empty_object_is_a_shape_change` |
| Numeric `id` | `UNKNOWN` `identifier_type`, never compared | `test_hackernews_numeric_id_is_not_compared` |
| A large record with unrelated fields | `FOUND`; only `id` is read | `test_hackernews_large_record_still_matches` |

## keybase - `json_null_field`, identifier `them.basics.username`

| Edge case | What the collector does | Test |
| --- | --- | --- |
| `them` as an object (the live shape, 2026-12-05) | `FOUND` | `test_keybase_record_may_be_an_object_or_a_list` |
| `them` as a one-element list | `FOUND`, same record | `test_keybase_record_may_be_an_object_or_a_list` |
| `status.code 205` with no `them` key | `NOT_FOUND`: the code is the documented absence signal | `test_keybase_status_205_without_a_record_is_an_absence` |
| `them: null` | `NOT_FOUND` (the null record) | `test_200_absence_bodies_are_verified_absences[keybase]` |
| `them: []` | `NOT_FOUND` (empty record list) | `test_keybase_empty_record_list_is_an_absence` |
| A record without `basics` | `UNKNOWN` `missing_identifier` + a warning | `test_keybase_record_without_basics_is_inconclusive` |
| No `status` object at all | the record itself decides; `FOUND` when it names the handle | `test_keybase_missing_status_object_still_matches` |
| A code that is neither 0 nor 205 | `UNKNOWN` `unknown_platform_status`, never guessed either way | `test_unknown_platform_status_code_is_neither_absence_nor_hit` |

## reddit - catalogued, disabled by default

Reddit is the sixth catalog entry and it stays `enabled_by_default=False`. Its
endpoint answered `403` for two existing accounts and for a handle that cannot
exist, in both captures, so no setting of this collector could turn its answers
into findings. The detection rules are still written and tested, because the
platform may be enabled deliberately after a capture from another network shows
a clean existing/absent pair.

| Edge case | What the collector does | Test |
| --- | --- | --- |
| `data.name` names the handle | `FOUND`; the identifier path is `data.name` | `test_reddit_nested_identifier_path` |
| Error envelope (`message`/`error`) with `200` | `UNKNOWN` `missing_identifier`, never an absence | `test_reddit_error_body_with_200_is_not_an_absence` |
| `403` (observed for every probe) | `ERROR` `client_refused`, or `policy_block` when the body is a challenge | `test_403_without_rate_limit_headers_is_an_error` |
| Is it enabled? | no: `enabled_by_default` is false and carries a reason | `test_reddit_is_still_disabled` |

---

## The failure classes every platform shares

`app/collectors/detection.py` carries one closed vocabulary, `ERROR_CLASSES`, and
every non-definitive finding names its class in `detail.error_class`:

| Class | Situation |
| --- | --- |
| `rate_limited` | `429`, or `403` with `retry-after` or a zero remaining count |
| `client_refused` | `401`/`403` with no rate-limit or challenge evidence |
| `policy_block` | a bot challenge in the body; no attempt is made to solve it |
| `server_error_transient` | a `5xx` on the only attempt |
| `server_error_persistent` | a `5xx` that survived the retry budget |
| `redirect_unexpected` | a `3xx` that is not an existence signal |
| `unexpected_status` | any other non-200 status |
| `dns_failure` | name resolution failed, by exception class or message |
| `connect_timeout` / `total_timeout` | the connect phase timed out / the whole request did |
| `connection_reset` | the peer dropped the connection mid-response |
| `connect_failure` | the connection could not be established |
| `transport_failure` | an unclassified transport error |
| `network_blocked` / `redirect_blocked` | the network policy stopped the request, or a redirect it does not approve |
| `response_limits` / `redirect_limit` | the response was too large, or the redirect chain too long |
| `not_json` | a `200` body that is not JSON |
| `shape_mismatch` | a body whose type is not the documented one |
| `missing_identifier` | a record that lost the identifier field (also logs a warning) |
| `identifier_type` | the identifier is not text |
| `unexpected_identifier` | the platform returned a different account |
| `unknown_platform_status` | a platform status code the collector does not document |
| `unknown_detection_mode` | a catalog entry whose shape the interpreter cannot read |

`tests/test_collector_errors.py` asserts that every class is reachable, that no
detection invents a class outside the list, and that no two classes share an
evidence sentence.

## No response text is ever stored

A finding carries facts about a comparison, never a string the platform wrote.
There is no exception clause: a record naming a different account leaves
`identifier_matched: false`, `identifier_shape` (`handle` or `not-a-handle`) and
`returned_count`, and the identifier itself is dropped. A record that matches
leaves no identifier either - the handle is already in the request. A value
copied out of a record is kept only when it is a token from a fixed vocabulary
(`detail.account_type`), so no arbitrary body text can reach storage.
`tests/test_collector_evidence.py::test_no_platform_string_is_stored_in_a_finding`
asserts it for every catalog platform.

---

# Added in Phase 3.2

The seven platforms below were admitted on 2026-12-05 from
`phase3-evidence/platform-candidates-2026-12-05T16-32-48Z.json`. Each one answers
`200` with a record naming the account for a handle that exists and `404` for one
that cannot, which is the same clean pair the first five were admitted on. The
situations table in `tests/test_collector_edge_cases.py` now covers all twelve
verified platforms, so every row below runs against a fixture.

## devto - `json_object`, identifier `username`

| Edge case | What the collector does | Test |
| --- | --- | --- |
| Record names the handle | `FOUND`, verified, confidence 0.95 | `test_every_platform_has_the_required_fixture[devto-existing]` |
| Record names a different handle | `UNKNOWN` `unexpected_identifier`; `detail` records that the identifier did not match and whether it was handle-shaped, and the returned text itself is not stored | `test_every_platform_has_the_required_fixture[devto-renamed]` |
| `404` in the platform's own absent shape | `NOT_FOUND`, verified, confidence 0.9, "at the time of the check" | `test_every_platform_has_the_required_fixture[devto-absence]` |
| `200` with a non-JSON body | `UNKNOWN`, never a hit | `test_every_platform_has_the_required_fixture[devto-non_json]` |
| `200` with the wrong container (a list where an object is expected) | `UNKNOWN` `wrong_shape` | `test_every_platform_has_the_required_fixture[devto-wrong_shape]` |
| Record loses the identifier field | `UNKNOWN` `missing_identifier` plus a warning | `test_identifier_shape_change_is_unknown_and_warns[devto]` |
| `429` | `RATE_LIMITED`, never a negative finding | `test_every_platform_has_the_required_fixture[devto-rate_limited]` |
| `403` | `ERROR`, never a negative finding | `test_every_platform_has_the_required_fixture[devto-forbidden]` |
| `5xx` | `ERROR` | `test_every_platform_has_the_required_fixture[devto-server_error]` |
| Connection failure | `ERROR` | `test_every_platform_has_the_required_fixture[devto-transport_failure]` |
| Handle the platform's own pattern rejects | rejected before any request is sent | `test_invalid_handle_never_reaches_the_network[devto]` |
| Handle containing a dot or a slash | rejected by the pattern before the lookup query is built, so no malformed query reaches the API | `test_invalid_handle_never_reaches_the_network[devto]` |

## dockerhub - `json_object`, identifier `username`

| Edge case | What the collector does | Test |
| --- | --- | --- |
| Record names the handle | `FOUND`, verified, confidence 0.95 | `test_every_platform_has_the_required_fixture[dockerhub-existing]` |
| Record names a different handle | `UNKNOWN` `unexpected_identifier`; `detail` records that the identifier did not match and whether it was handle-shaped, and the returned text itself is not stored | `test_every_platform_has_the_required_fixture[dockerhub-renamed]` |
| `404` in the platform's own absent shape | `NOT_FOUND`, verified, confidence 0.9, "at the time of the check" | `test_every_platform_has_the_required_fixture[dockerhub-absence]` |
| `200` with a non-JSON body | `UNKNOWN`, never a hit | `test_every_platform_has_the_required_fixture[dockerhub-non_json]` |
| `200` with the wrong container (a list where an object is expected) | `UNKNOWN` `wrong_shape` | `test_every_platform_has_the_required_fixture[dockerhub-wrong_shape]` |
| Record loses the identifier field | `UNKNOWN` `missing_identifier` plus a warning | `test_identifier_shape_change_is_unknown_and_warns[dockerhub]` |
| `429` | `RATE_LIMITED`, never a negative finding | `test_every_platform_has_the_required_fixture[dockerhub-rate_limited]` |
| `403` | `ERROR`, never a negative finding | `test_every_platform_has_the_required_fixture[dockerhub-forbidden]` |
| `5xx` | `ERROR` | `test_every_platform_has_the_required_fixture[dockerhub-server_error]` |
| Connection failure | `ERROR` | `test_every_platform_has_the_required_fixture[dockerhub-transport_failure]` |
| Handle the platform's own pattern rejects | rejected before any request is sent | `test_invalid_handle_never_reaches_the_network[dockerhub]` |
| Upper-case handle | rejected: Docker Hub handles are lower case only | `test_invalid_handle_never_reaches_the_network[dockerhub]` |

## mastodon - `json_object`, identifier `username`

| Edge case | What the collector does | Test |
| --- | --- | --- |
| Record names the handle | `FOUND`, verified, confidence 0.95 | `test_every_platform_has_the_required_fixture[mastodon-existing]` |
| Record names a different handle | `UNKNOWN` `unexpected_identifier`; `detail` records that the identifier did not match and whether it was handle-shaped, and the returned text itself is not stored | `test_every_platform_has_the_required_fixture[mastodon-renamed]` |
| `404` in the platform's own absent shape | `NOT_FOUND`, verified, confidence 0.9, "at the time of the check" | `test_every_platform_has_the_required_fixture[mastodon-absence]` |
| `200` with a non-JSON body | `UNKNOWN`, never a hit | `test_every_platform_has_the_required_fixture[mastodon-non_json]` |
| `200` with the wrong container (a list where an object is expected) | `UNKNOWN` `wrong_shape` | `test_every_platform_has_the_required_fixture[mastodon-wrong_shape]` |
| Record loses the identifier field | `UNKNOWN` `missing_identifier` plus a warning | `test_identifier_shape_change_is_unknown_and_warns[mastodon]` |
| `429` | `RATE_LIMITED`, never a negative finding | `test_every_platform_has_the_required_fixture[mastodon-rate_limited]` |
| `403` | `ERROR`, never a negative finding | `test_every_platform_has_the_required_fixture[mastodon-forbidden]` |
| `5xx` | `ERROR` | `test_every_platform_has_the_required_fixture[mastodon-server_error]` |
| Connection failure | `ERROR` | `test_every_platform_has_the_required_fixture[mastodon-transport_failure]` |
| Handle the platform's own pattern rejects | rejected before any request is sent | `test_invalid_handle_never_reaches_the_network[mastodon]` |
| `acct` is `user@instance` for a remote account | the entry compares `username`, the local part; a `NOT_FOUND` means "not on mastodon.social", not "does not exist" | `test_every_platform_has_the_required_fixture[mastodon-existing]` |

## chesscom - `json_object`, identifier `username`

| Edge case | What the collector does | Test |
| --- | --- | --- |
| Record names the handle | `FOUND`, verified, confidence 0.95 | `test_every_platform_has_the_required_fixture[chesscom-existing]` |
| Record names a different handle | `UNKNOWN` `unexpected_identifier`; `detail` records that the identifier did not match and whether it was handle-shaped, and the returned text itself is not stored | `test_every_platform_has_the_required_fixture[chesscom-renamed]` |
| `404` in the platform's own absent shape | `NOT_FOUND`, verified, confidence 0.9, "at the time of the check" | `test_every_platform_has_the_required_fixture[chesscom-absence]` |
| `200` with a non-JSON body | `UNKNOWN`, never a hit | `test_every_platform_has_the_required_fixture[chesscom-non_json]` |
| `200` with the wrong container (a list where an object is expected) | `UNKNOWN` `wrong_shape` | `test_every_platform_has_the_required_fixture[chesscom-wrong_shape]` |
| Record loses the identifier field | `UNKNOWN` `missing_identifier` plus a warning | `test_identifier_shape_change_is_unknown_and_warns[chesscom]` |
| `429` | `RATE_LIMITED`, never a negative finding | `test_every_platform_has_the_required_fixture[chesscom-rate_limited]` |
| `403` | `ERROR`, never a negative finding | `test_every_platform_has_the_required_fixture[chesscom-forbidden]` |
| `5xx` | `ERROR` | `test_every_platform_has_the_required_fixture[chesscom-server_error]` |
| Connection failure | `ERROR` | `test_every_platform_has_the_required_fixture[chesscom-transport_failure]` |
| Handle the platform's own pattern rejects | rejected before any request is sent | `test_invalid_handle_never_reaches_the_network[chesscom]` |
| Absent body is `{"code":0,"message":"User ... not found."}` on a `404` | the status decides the absence; the message text is not parsed and not stored | `test_every_platform_has_the_required_fixture[chesscom-absence]` |

## lichess - `json_object`, identifier `username`

| Edge case | What the collector does | Test |
| --- | --- | --- |
| Record names the handle | `FOUND`, verified, confidence 0.95 | `test_every_platform_has_the_required_fixture[lichess-existing]` |
| Record names a different handle | `UNKNOWN` `unexpected_identifier`; `detail` records that the identifier did not match and whether it was handle-shaped, and the returned text itself is not stored | `test_every_platform_has_the_required_fixture[lichess-renamed]` |
| `404` in the platform's own absent shape | `NOT_FOUND`, verified, confidence 0.9, "at the time of the check" | `test_every_platform_has_the_required_fixture[lichess-absence]` |
| `200` with a non-JSON body | `UNKNOWN`, never a hit | `test_every_platform_has_the_required_fixture[lichess-non_json]` |
| `200` with the wrong container (a list where an object is expected) | `UNKNOWN` `wrong_shape` | `test_every_platform_has_the_required_fixture[lichess-wrong_shape]` |
| Record loses the identifier field | `UNKNOWN` `missing_identifier` plus a warning | `test_identifier_shape_change_is_unknown_and_warns[lichess]` |
| `429` | `RATE_LIMITED`, never a negative finding | `test_every_platform_has_the_required_fixture[lichess-rate_limited]` |
| `403` | `ERROR`, never a negative finding | `test_every_platform_has_the_required_fixture[lichess-forbidden]` |
| `5xx` | `ERROR` | `test_every_platform_has_the_required_fixture[lichess-server_error]` |
| Connection failure | `ERROR` | `test_every_platform_has_the_required_fixture[lichess-transport_failure]` |
| Handle the platform's own pattern rejects | rejected before any request is sent | `test_invalid_handle_never_reaches_the_network[lichess]` |
| Record carries both `id` and `username` | the entry compares `username`; `id` is not read as the identifier | `test_every_platform_has_the_required_fixture[lichess-existing]` |

## mixcloud - `json_object`, identifier `username`

| Edge case | What the collector does | Test |
| --- | --- | --- |
| Record names the handle | `FOUND`, verified, confidence 0.95 | `test_every_platform_has_the_required_fixture[mixcloud-existing]` |
| Record names a different handle | `UNKNOWN` `unexpected_identifier`; `detail` records that the identifier did not match and whether it was handle-shaped, and the returned text itself is not stored | `test_every_platform_has_the_required_fixture[mixcloud-renamed]` |
| `404` in the platform's own absent shape | `NOT_FOUND`, verified, confidence 0.9, "at the time of the check" | `test_every_platform_has_the_required_fixture[mixcloud-absence]` |
| `200` with a non-JSON body | `UNKNOWN`, never a hit | `test_every_platform_has_the_required_fixture[mixcloud-non_json]` |
| `200` with the wrong container (a list where an object is expected) | `UNKNOWN` `wrong_shape` | `test_every_platform_has_the_required_fixture[mixcloud-wrong_shape]` |
| Record loses the identifier field | `UNKNOWN` `missing_identifier` plus a warning | `test_identifier_shape_change_is_unknown_and_warns[mixcloud]` |
| `429` | `RATE_LIMITED`, never a negative finding | `test_every_platform_has_the_required_fixture[mixcloud-rate_limited]` |
| `403` | `ERROR`, never a negative finding | `test_every_platform_has_the_required_fixture[mixcloud-forbidden]` |
| `5xx` | `ERROR` | `test_every_platform_has_the_required_fixture[mixcloud-server_error]` |
| Connection failure | `ERROR` | `test_every_platform_has_the_required_fixture[mixcloud-transport_failure]` |
| Handle the platform's own pattern rejects | rejected before any request is sent | `test_invalid_handle_never_reaches_the_network[mixcloud]` |
| Body served as `text/javascript` | parsed as JSON; a body that is not JSON is `UNKNOWN`, never a hit | `test_every_platform_has_the_required_fixture[mixcloud-existing]` |

## gitea - `json_object`, identifier `login`

| Edge case | What the collector does | Test |
| --- | --- | --- |
| Record names the handle | `FOUND`, verified, confidence 0.95 | `test_every_platform_has_the_required_fixture[gitea-existing]` |
| Record names a different handle | `UNKNOWN` `unexpected_identifier`; `detail` records that the identifier did not match and whether it was handle-shaped, and the returned text itself is not stored | `test_every_platform_has_the_required_fixture[gitea-renamed]` |
| `404` in the platform's own absent shape | `NOT_FOUND`, verified, confidence 0.9, "at the time of the check" | `test_every_platform_has_the_required_fixture[gitea-absence]` |
| `200` with a non-JSON body | `UNKNOWN`, never a hit | `test_every_platform_has_the_required_fixture[gitea-non_json]` |
| `200` with the wrong container (a list where an object is expected) | `UNKNOWN` `wrong_shape` | `test_every_platform_has_the_required_fixture[gitea-wrong_shape]` |
| Record loses the identifier field | `UNKNOWN` `missing_identifier` plus a warning | `test_identifier_shape_change_is_unknown_and_warns[gitea]` |
| `429` | `RATE_LIMITED`, never a negative finding | `test_every_platform_has_the_required_fixture[gitea-rate_limited]` |
| `403` | `ERROR`, never a negative finding | `test_every_platform_has_the_required_fixture[gitea-forbidden]` |
| `5xx` | `ERROR` | `test_every_platform_has_the_required_fixture[gitea-server_error]` |
| Connection failure | `ERROR` | `test_every_platform_has_the_required_fixture[gitea-transport_failure]` |
| Handle the platform's own pattern rejects | rejected before any request is sent | `test_invalid_handle_never_reaches_the_network[gitea]` |
| `404` body carries a swagger URL | the status decides the absence; nothing in the body is read as a record | `test_every_platform_has_the_required_fixture[gitea-absence]` |

---

# The 404 rule (Phase 3.2.1, made structural in Phase 3.2.3)

Every row above that mentions a `404` means a 404 **in the platform's own absent
shape**: the media type, the exact set of keys in the body and the wording of the
values all have to match what the capture recorded. That rule applies to every
platform in this document, and it is the same for all of them.

| Edge case | What the collector does | Test |
| --- | --- | --- |
| `404` with an HTML body (nginx, a proxy, a CDN error page) | `UNKNOWN` `absent_shape_unverified`; the observation is recorded, the account is not called absent | `test_a_404_that_is_not_the_platforms_shape_is_unknown[html-proxy-page-*]` |
| `404` carrying a bot challenge | `UNKNOWN` `absent_shape_unverified`, never a negative finding | `test_a_404_that_is_not_the_platforms_shape_is_unknown[bot-challenge-*]` |
| `404` with JSON that is not the platform's absent body | `UNKNOWN` `absent_shape_unverified` | `test_a_404_that_is_not_the_platforms_shape_is_unknown[foreign-json-*]` |
| `404` with the platform's absent keys but different wording | `UNKNOWN` `absent_shape_unverified`: a shape change, not an absence | `test_a_404_that_is_not_the_platforms_shape_is_unknown[reworded-absence-*]` |
| `404` in the recorded shape | `NOT_FOUND`, verified, 0.9 | `test_the_recorded_absent_body_is_a_verified_absence` |
| The platform's absent body text | never stored: matched only | `test_nothing_the_platform_wrote_reaches_the_finding` |

Why: the Phase 3.2 capture itself shows that a 404 is not an existence signal.
bitbucket, hackerone and the lemmy probe answered 404 for handles that exist, and
a proxy or WAF answers 404 for anything. The per-platform matrix of what a 404
now produces is `phase3-evidence/phase321/ABSENT_SHAPE_MATRIX.md`.

## The rule is structural, not textual (Phase 3.2.3)

The review of `5908919` found that the three checks above were textual: the
wording was searched over the whole body, the keys only had to be present, the
non-JSON branch accepted the wording with no keys at all, and the content type
was a substring test. Each of those let a gateway or a proxy body through. The
rule is now structural, and every bypass is a test:

| Edge case | What the collector does | Test |
| --- | --- | --- |
| The platform's wording buried in a longer value (`Repository access blocked, resource not found`) | `UNKNOWN`: each declared value is fullmatched from end to end, never searched | `test_the_platform_wording_inside_a_longer_string_is_not_an_absence` |
| A gateway body with one overlapping key (`{"status":502,"detail":"backend not found"}`) | `UNKNOWN`: the key set must equal the captured set exactly | `test_a_gateway_not_found_body_is_not_an_absence` |
| The recorded body plus one extra key | `UNKNOWN`: a different shape is not an absence | `test_an_extra_key_is_a_different_shape` |
| An HTML block page served with `application/json` | `UNKNOWN`: there is no text fallback for a JSON platform | `test_a_json_body_that_does_not_parse_is_not_an_absence` |
| `text/html; application/json` | `UNKNOWN`: the media type is parsed before the `;` and compared for equality | `test_a_mixed_content_type_is_not_the_platforms_media_type` |
| `application/jsonx` | `UNKNOWN`: no substring match | `test_a_content_type_that_merely_contains_the_media_type_is_not_an_absence` |
| A 404 in the shape reddit used to declare | `UNKNOWN`: reddit declares no absent shape, because its probe was a 403 with an HTML body | `test_a_404_in_the_shape_reddit_used_to_declare_is_unknown` |
| `Retry-After: ^2`, `45` or any non-ASCII digit | `RATE_LIMITED` with the fixed label `unreadable`; the value is never stored and never reaches `int` | `test_a_retry_after_that_is_not_ascii_digits_is_unreadable` |
| The recorded absent body, exactly as captured | `NOT_FOUND`, verified, 0.9 | `test_the_recorded_absent_body_is_a_verified_absence` |

The per-platform table of what each response produces is
`phase3-evidence/phase323/ABSENT_SHAPE_STRICTNESS.md`, generated by
`scripts/build_absent_shape_strictness.py` from the interpreter itself; the script
exits non-zero if any row disagrees with the rule.

---

# Target kinds in the plan (Phase 3.2.2)

A target is a username, an email address or a phone number. A source can only
answer for the kinds it declares, so a pair the source cannot answer for is not
planned at all: no request is built, the value is not disclosed to that platform,
and no transport-only finding is recorded for it.

| Edge case | What the engine does | Test |
| --- | --- | --- |
| Email target, any catalog platform | no task is planned; zero requests; `total_tasks` 0 | `test_an_email_target_is_planned_against_no_catalog_source`, `test_an_email_investigation_sends_no_request_at_all` |
| Phone target, any catalog platform | no task is planned; zero requests | `test_a_phone_target_is_planned_against_no_catalog_source`, `test_a_phone_investigation_sends_no_request_at_all` |
| Username target | the plan is unchanged: one task per platform, catalog order, contiguous indices | `test_a_username_plan_is_unchanged`, `test_a_username_investigation_still_sends_its_request` |
| Mixed investigation | only the username pairs are planned; `total_tasks` equals the tasks that will run | `test_a_mixed_investigation_plans_only_the_pairs_a_source_can_answer`, `test_the_total_matches_the_tasks_that_exist` |
| A durable task row that predates the rule | no request is sent; the task ends `cancelled`, the finding `UNKNOWN` and `inconclusive`, with an evidence sentence saying no request was sent | `test_the_worker_sends_nothing_for_a_kind_the_source_cannot_answer` |
| A source with no collector | the engine's built-in capability applies: username only | `test_the_default_capability_leaves_an_email_target_unplanned` |

The per-platform matrix is `phase3-evidence/phase322/KIND_MATRIX.md`, generated by
`scripts/build_kind_matrix.py` from the planning code itself.

## A 404 the host also returns for a wrong route (Phase 3.4)

A bogus route under the same API prefix is what an absence has to be
distinguishable from; the site root is not a fair comparison. Measured that way,
GitHub alone answers a missing route with the same body it answers a missing
account, so its absence is `NOT_FOUND` with `verification=indicator` and
confidence 0.5, and the evidence sentence says why. The other eight answer a route
404 differently and keep `verified`, 0.9 - including mixcloud, whose route 404 says
`Upload does not exist.` where its account 404 says `User does not exist.`.
See `phase3-evidence/phase34/ROUTE_404_COMPARISON.md`.
