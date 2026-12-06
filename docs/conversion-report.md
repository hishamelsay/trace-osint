# Conversion report: tracehound API definitions to TRACE platforms

Read from `sites.json`: **119** active definitions, of which **54** talk to a JSON API and **65** read an HTML page. This script covers the API ones; the HTML ones are a separate job and are not counted below.

| Outcome | Count |
|---|---|
| converted | 30 |
| of those, complete enough to load today | 21 |
| needs a fact this catalog does not hold | 0 |
| needs a captured existing/absent pair | 2 |
| refused: the terms forbid automated access | 2 |
| refused | 20 |
| **total API definitions** | **54** |

## Converted

| Definition | Rule | How it maps | Loadable |
|---|---|---|---|
| Mixcloud | `{"found_if": "username"}` | identifier_path=[], identifier_field='username' | yes |
| Anaconda | `{"found_if": "login"}` | identifier_path=[], identifier_field='login' | not yet |
| Bitbucket | `{"found_if": "slug"}` | identifier_path=[], identifier_field='slug' | yes |
| Codeberg | `{"found_if": "login"}` | identifier_path=[], identifier_field='login' | yes |
| Codeforces | `{"found_if": "result.0.handle", "not_found_status": [400, 404]}` | identifier_path=['result', '0'], identifier_field='handle' | not yet |
| GitLab | `{"found_if": "0.username"}` | identifier_path=['0'], identifier_field='username' | yes |
| Gitee | `{"found_if": "login"}` | identifier_path=[], identifier_field='login' | not yet |
| Hex.pm | `{"found_if": "username"}` | identifier_path=[], identifier_field='username' | not yet |
| Keybase | `{"found_if": "them"}` | identifier_path=[], identifier_field='them' | not yet |
| Launchpad | `{"found_if": "name"}` | identifier_path=[], identifier_field='name' | not yet |
| RubyGems | `{"match_field": "handle", "items_path": ""}` | a single record, identifier_field='handle' | yes |
| Scratch | `{"found_if": "username"}` | identifier_path=[], identifier_field='username' | not yet |
| crates.io | `{"found_if": "user.login"}` | identifier_path=['user'], identifier_field='login' | yes |
| npm | `{"found_if": "objects.0"}` | identifier_path=['objects'], identifier_field='0' | not yet |
| Chess.com | `{"found_if": "username"}` | identifier_path=[], identifier_field='username' | yes |
| Ask Different | `{"match_field": "display_name", "items_path": "items"}` | json_array with record_wrapper=['items'], identifier_field='display_name' | yes |
| Ask Ubuntu | `{"match_field": "display_name", "items_path": "items"}` | json_array with record_wrapper=['items'], identifier_field='display_name' | yes |
| Chemistry | `{"match_field": "display_name", "items_path": "items"}` | json_array with record_wrapper=['items'], identifier_field='display_name' | yes |
| English Language | `{"match_field": "display_name", "items_path": "items"}` | json_array with record_wrapper=['items'], identifier_field='display_name' | yes |
| Gaming Q&A | `{"match_field": "display_name", "items_path": "items"}` | json_array with record_wrapper=['items'], identifier_field='display_name' | yes |
| Mathematics | `{"match_field": "display_name", "items_path": "items"}` | json_array with record_wrapper=['items'], identifier_field='display_name' | yes |
| Photography | `{"match_field": "display_name", "items_path": "items"}` | json_array with record_wrapper=['items'], identifier_field='display_name' | yes |
| Physics | `{"match_field": "display_name", "items_path": "items"}` | json_array with record_wrapper=['items'], identifier_field='display_name' | yes |
| Server Fault | `{"match_field": "display_name", "items_path": "items"}` | json_array with record_wrapper=['items'], identifier_field='display_name' | yes |
| Stack Overflow | `{"match_field": "display_name", "items_path": "items"}` | json_array with record_wrapper=['items'], identifier_field='display_name' | yes |
| Super User | `{"match_field": "display_name", "items_path": "items"}` | json_array with record_wrapper=['items'], identifier_field='display_name' | yes |
| Travel | `{"match_field": "display_name", "items_path": "items"}` | json_array with record_wrapper=['items'], identifier_field='display_name' | yes |
| Unix & Linux | `{"match_field": "display_name", "items_path": "items"}` | json_array with record_wrapper=['items'], identifier_field='display_name' | yes |
| Wikipedia | `{"found_if_absent": "query.users.0.missing"}` | absent_marker_path=['query', 'users', '0', 'missing'], identifier_path=['query', 'users', '0'], identifier_field='name' | yes |
| Duolingo | `{"found_if": "users.0.username"}` | identifier_path=['users', '0'], identifier_field='username' | not yet |

## Refused or blocked

| Definition | Rule | Outcome | Why |
|---|---|---|---|
| Medium | `{"status_only": true}` | needs a captured existing/absent pair | The rule reads the status only, which maps onto html_status. TRACE refuses an html_status platform without a capture showing the status tells an existing account from a missing one, and that capture does not exist here. |
| Codewars | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| DEV Community | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Docker Hub | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Gravatar | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| LeetCode | `{"found_if": "data.matchedUser"}` | refused: the terms forbid automated access | The platform's terms forbid automated access (https://leetcode.com/terms/), so the definition is not converted: a checker that calls it would be built on a prohibition rather than on permission. |
| Minecraft | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Packagist | `{"status_only": true}` | needs a captured existing/absent pair | The rule reads the status only, which maps onto html_status. TRACE refuses an html_status platform without a capture showing the status tells an existing account from a missing one, and that capture does not exist here. |
| Lichess | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Bitwarden Community | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Discourse Meta | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Let's Encrypt Community | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Obsidian Forum | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| OpenAI Community | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Python Community | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Rust Users | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| n8n Community | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Bluesky | `{"not_found_status": [400, 404]}` | refused | The rule names only the statuses that mean absent, and never says what means present, so what is left is 'any other status means found' - a 200 on an error page included. |
| Hacker News | `{"found_if": ""}` | refused | The rule tests the whole body for truthiness. That is not an identifier, so there is no field for TRACE to compare the handle with. |
| Mastodon | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Pixelfed | `{"not_found_status": [400, 404]}` | refused | The rule names only the statuses that mean absent, and never says what means present, so what is left is 'any other status means found' - a 200 on an error page included. |
| Dailymotion | `{"found_if": "id"}` | refused: the terms forbid automated access | The platform's terms forbid automated access (https://www.dailymotion.com/legal/terms), so the definition is not converted: a checker that calls it would be built on a prohibition rather than on permission. |
| Kick | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| TikTok | `{"not_found_status": [400, 404]}` | refused | The rule names only the statuses that mean absent, and never says what means present, so what is left is 'any other status means found' - a 200 on an error page included. |

## What a converted entry still needs

TRACE requires `policy_url`, `policy_note` and `rate_limit_note` on every platform. 21 of 30 converted entries carry all three, each read from the page recorded in `docs/platform-facts.json`. The rest carry them empty on purpose, because no page was read for them: Anaconda, Codeforces, Gitee, Hex.pm, Keybase, Launchpad, Scratch, npm, Duolingo. A loader refuses an entry until they are filled in.

Every converted entry is a **candidate**: TRACE enables a platform only after a capture shows one handle that exists and one that cannot, which is also what settles the one semantic difference - tracehound asks whether a field is present, TRACE additionally requires it to equal the handle, so a record naming a different account comes back unknown instead of found.

## Blocked, grouped by what would unblock them

- **found_if on the whole body** (1): Hacker News
- **no rule: any 200 means found** (16): Codewars, DEV Community, Docker Hub, Gravatar, Minecraft, Lichess, Bitwarden Community, Discourse Meta, Let's Encrypt Community, Obsidian Forum, OpenAI Community, Python Community, Rust Users, n8n Community, Mastodon, Kick
- **not_found_status alone: found is undefined** (3): Bluesky, Pixelfed, TikTok
- **status_only: needs a capture** (2): Medium, Packagist
- **terms forbid automated access** (2): LeetCode, Dailymotion

