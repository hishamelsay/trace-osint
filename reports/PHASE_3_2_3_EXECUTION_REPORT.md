# Phase 3.2.3 execution report - the absent-shape rule is structural

Parent commit: `2c5c41a94809afd43898031684a59a8d98304a24` (Phase 3.2.2).
Scope: one defect class, one commit, separate from Phase 3.3.

## The directive, verbatim

> The review of 5908919 does not clear. I read the code and confirmed its finding
> myself: the absent-shape rule is not what the docstring says it is.
>
> Confirmed in 5908919:
> - detection.py line 334 runs absent_body_pattern as re.search over the WHOLE body,
>   not against the value of the declared key. So `{"message":"Repository access
>   blocked, resource not found"}` on github is a verified absence at 0.9.
> - line 320 only tests that the declared keys are present, not what they contain,
>   so `{"status":502,"detail":"backend not found"}` satisfies devto's single key "status".
> - the non-JSON branch at line 303 returns a verified absence whenever the pattern
>   matches the raw body, with no key requirement at all, so `<html>404 not found -
>   blocked by proxy</html>` passes with a lying application/json header.
> - the content-type test at line 284 is a substring test, so `text/html;
>   application/json` passes.
> - reddit declares an absent shape whose probe was 403 text/html, so its shape was
>   never observed; it is a guessed signal in a catalog whose own docstring forbids them.
> - _retry_after_seconds uses str.isdigit(), which is True for "^2" and for
>   Arabic-Indic digits, and int("^2") raises out of interpret().
>
> Fix it as 3.2.3, and make the rule structural rather than textual:
> 1. The body must parse as JSON and the declared key must exist, and the pattern
>    must fullmatch that key's VALUE, anchored at both ends, case-insensitive at
>    most. No search over the whole body, ever.
> 2. The payload's key set must match the declared keys exactly. An extra key is a
>    different shape, and a different shape is UNKNOWN.
> 3. The content-type must be parsed to its media type before the semicolon and
>    compared exactly against the declared list. No substring.
> 4. No text fallback for JSON platforms. A platform whose captured absent body is
>    not JSON may declare a non-JSON shape only if that exact body is in the
>    capture, and then it is a fullmatch on that recorded body.
> 5. Reddit declares no absent shape until its absence is captured. Remove the
>    guessed one.
> 6. _retry_after_seconds accepts only ASCII digits, ^[0-9]{1,6}$, and rejects
>    everything else as unreadable.
>
> Every bypass the reviewer reproduced becomes a test: the gateway "not found"
> bodies for dockerhub, github, devto and lichess, the extra-key case, the
> non-JSON-with-JSON-header case, the mixed content-type case, the reddit guessed
> shape, and Retry-After "^2". Commit as 3.2.3 and tell me the hash. Then resume 3.3.

## The six items, answered one by one

**1. JSON, declared key, fullmatch on the value.** The body must parse as JSON; the
declared leaf paths must exist; each declared value is `re.fullmatch`ed from end to
end with `re.IGNORECASE`. There is no `re.search` anywhere in the path, and the raw
body is never matched. `{"message":"Repository access blocked, resource not found"}`
on github is now `UNKNOWN` (its key set is not github's, and the value does not
fullmatch `Not Found`). Test:
`test_the_platform_wording_inside_a_longer_string_is_not_an_absence` (every
documented platform, wording appended to the recorded value).

**2. Exact key set.** The body is flattened to leaf paths and compared with the
declared paths for set equality; an extra key at any depth is a different shape.
`{"status":502,"detail":"backend not found"}` is `UNKNOWN` for devto because its key
set is `{status, detail}`, not `{error, status}`. Tests:
`test_a_gateway_not_found_body_is_not_an_absence` (20 gateway bodies across the nine
platforms) and `test_an_extra_key_is_a_different_shape` (the recorded body plus one
key, every platform).

**3. Media type parsed and compared exactly.** The header is split at the first `;`,
stripped and casefolded, then compared for membership in the declared tuple. No
substring test. Tests: `test_a_mixed_content_type_is_not_the_platforms_media_type`
(`text/html; application/json`) and
`test_a_content_type_that_merely_contains_the_media_type_is_not_an_absence`
(`application/jsonx`), both parametrised over every documented platform.

**4. No text fallback.** The non-JSON branch now returns `UNKNOWN` unconditionally;
`documented_404_text` no longer exists. No platform needed a text shape: all nine
captured absent bodies parse as JSON (mixcloud's is served as `text/javascript` and
parses). Test: `test_a_json_body_that_does_not_parse_is_not_an_absence` with the
HTML block page served under the platform's own JSON media type.

**5. Reddit declares no absent shape.** `absent_content_types` and
`absent_body_fields` are both empty for reddit, so a 404 from it can only be
`UNKNOWN`. Tests: `test_reddit_declares_no_absent_shape` and
`test_a_404_in_the_shape_reddit_used_to_declare_is_unknown`.

**6. Retry-After.** `^[0-9]{1,6}$` via `re.fullmatch`, then the existing 0-86400
bound. `"^2"`, `"45"`, `"45"`, `"1e3"`, `"12.5"`, `"abc"`, `"-5"`, `"9999999"` and
`" ^2 "` are all the fixed label `"unreadable"`, never `int()` and never stored.
Tests: `test_a_retry_after_that_is_not_ascii_digits_is_unreadable` and
`test_a_plain_ascii_retry_after_is_read`.

## What changed in the code

| File | Change |
| --- | --- |
| `app/collectors/models.py` | `absent_body_keys` + `absent_body_pattern` are replaced by `absent_body_fields: ((leaf path, pattern), ...)`. `absent_content_types` is documented as exact media types. |
| `app/collectors/detection.py` | `_absent_404` rewritten: parsed media type, JSON parse required, leaf-path set equality, per-field fullmatch, no text branch. New `_media_type` and `_json_leaves`; `_fixed_content_type` now takes the parsed media type. `_retry_after_seconds` uses `^[0-9]{1,6}$`. |
| `app/collectors/platforms.py` | Nine declarations replaced with the captured shapes (github, codeberg, devto, dockerhub, mastodon, chesscom, lichess, mixcloud, gitea). Reddit's guessed shape removed. |
| `tests/test_absent_shape_rule.py` | 81 new tests. |
| `tests/test_capture_contract.py` | One assertion tightened: `detail["absence"] == "documented_404_body"` (there is no text fallback). |
| `tests/test_collectors_integration.py` | The local GitHub stand-in now serves github's recorded absent body instead of `{"message":"Not Found"}`. Strengthened, not weakened: the previous fixture was a body github does not send. |
| `scripts/build_absent_shape_strictness.py` | New: measures five responses per platform through the real interpreter and exits non-zero if any disagrees. |
| Docs | `DETECTION_RELIABILITY.md`, `EDGE_CASES.md`, `PLATFORM_MATRIX.md`, `TESTING.md`, `README.md`. |

The declared shapes, taken from the capture, not from imagination:

| Platform | Media type | Declared leaf paths |
| --- | --- | --- |
| github | `application/json` | `message` = `Not Found`, `documentation_url`, `status` = `404` |
| codeberg | `application/json` | `message` = `user redirect does not exist [name: ...]`, `url` |
| devto | `application/json` | `error` = `not found`, `status` = `404` |
| dockerhub | `application/json` | `errinfo.username`, `message` = `User not found` |
| mastodon | `application/json` | `error` = `Record not found` |
| chesscom | `application/json` | `code` = `0`, `message` = `User "..." not found.` |
| lichess | `application/json` | `error` = `Not found` |
| mixcloud | `text/javascript` | `error.type`, `error.message` = `User does not exist.` |
| gitea | `application/json` | `message` = `user not found`, `url` |

`tests/test_absent_shape_rule.py::test_the_declaration_is_the_capture` asserts that
each declaration's leaf paths equal the captured body's leaf paths, so a declaration
cannot drift from the evidence.

## Verification

| Run | Before (`2c5c41a`) | After |
| --- | --- | --- |
| full suite | 1358 passed, 4 skipped | **1439 passed, 4 skipped** |
| `-m "not integration"` | 1303 passed, 4 skipped, 55 deselected | **1384 passed, 4 skipped, 55 deselected** |

81 new tests; no test removed; one fixture strengthened and one assertion tightened
(both listed above). The four skips are the platforms with no 404 absence shape
(gitlab, hackernews, keybase) and reddit, which now also declares none.

`phase3-evidence/phase323/ABSENT_SHAPE_STRICTNESS.md` is the measured per-platform
result: the recorded absent body is `NOT_FOUND` for all nine documented platforms,
and the extra-key, buried-wording, HTML-body-with-JSON-header and mixed-content-type
variants are `UNKNOWN` for all nine. The generator exits non-zero on disagreement.

## Judgement calls a reviewer could have made differently

1. **Key-set equality is generalised to leaf paths.** The directive says "key set";
   dockerhub (`errinfo.username`) and mixcloud (`error.type`, `error.message`) have
   object values, so a top-level-only key set could not express their shape. Leaf
   paths make the same rule work at any depth, and an extra nested key is a
   different shape too.
2. **mixcloud declares only `text/javascript`**, the media type it actually served,
   instead of `text/javascript` or `application/json` as before. If it starts
   serving `application/json`, the check goes `UNKNOWN` until someone recaptures.
   That is the strict direction, and it is the one the project's own rule asks for.
3. **Scalars are compared as their text** (`404`, `0`, `true`), so a platform that
   answers the number `404` and one that answers the string `"404"` both match a
   declared `404`. Both forms appear in the capture (github sends a string, devto a
   number), and the value is compared, never stored.
4. **Case-insensitive fullmatch** is kept, which the directive allows ("at most").
   `{"error":"NOT FOUND"}` on lichess is still a verified absence; a wording change
   of any other kind is not.

## Limitations

- A platform that rewords its absent response now stops producing negative findings
  until someone looks. That is intended, and it is the safe direction.
- `_interpret_page` still references `VerificationStatus.UNVERIFIED`, which does not
  exist. That is the page-mode defect you moved to the next batch; it is untouched
  here, and page mode remains the gate on the open decision.
- The `absent_shape_unverified` evidence sentence for a key-set mismatch says the
  body's keys are not the platform's keys. It does not say which key differed,
  because a key name is platform-written text; the observation is in the log, not
  the finding.

## Evidence

- `phase3-evidence/phase323/pytest_full.txt`, `pytest_unit.txt`, `test_counts.txt`
- `phase3-evidence/phase323/ABSENT_SHAPE_STRICTNESS.md`, `absent-shape-strictness.json`
- `phase3-evidence/phase323/parent_commit.txt`, `diff_stat.txt`, `git_status_precommit.txt`
