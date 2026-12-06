# Conversion report: tracehound API definitions to TRACE platforms

Read from `sites.json`: **119** active definitions, of which **54** talk to a JSON API and **65** read an HTML page. This script covers the API ones; the HTML ones are a separate job and are not counted below.

| Outcome | Count |
|---|---|
| converted | 14 |
| needs a primitive TRACE does not have | 18 |
| needs a captured existing/absent pair | 2 |
| refused | 20 |
| **total API definitions** | **54** |

## Converted

| Definition | Rule | How it maps |
|---|---|---|
| Mixcloud | `{"found_if": "username"}` | identifier_path=[], identifier_field='username' |
| Anaconda | `{"found_if": "login"}` | identifier_path=[], identifier_field='login' |
| Bitbucket | `{"found_if": "slug"}` | identifier_path=[], identifier_field='slug' |
| Codeberg | `{"found_if": "login"}` | identifier_path=[], identifier_field='login' |
| Gitee | `{"found_if": "login"}` | identifier_path=[], identifier_field='login' |
| Hex.pm | `{"found_if": "username"}` | identifier_path=[], identifier_field='username' |
| Keybase | `{"found_if": "them"}` | identifier_path=[], identifier_field='them' |
| Launchpad | `{"found_if": "name"}` | identifier_path=[], identifier_field='name' |
| LeetCode | `{"found_if": "data.matchedUser"}` | identifier_path=['data'], identifier_field='matchedUser' |
| RubyGems | `{"match_field": "handle", "items_path": ""}` | a single record, identifier_field='handle' |
| Scratch | `{"found_if": "username"}` | identifier_path=[], identifier_field='username' |
| crates.io | `{"found_if": "user.login"}` | identifier_path=['user'], identifier_field='login' |
| Chess.com | `{"found_if": "username"}` | identifier_path=[], identifier_field='username' |
| Dailymotion | `{"found_if": "id"}` | identifier_path=[], identifier_field='id' |

## Refused or blocked

| Definition | Rule | Outcome | Why |
|---|---|---|---|
| Medium | `{"status_only": true}` | needs a captured existing/absent pair | The rule reads the status only, which maps onto html_status. TRACE refuses an html_status platform without a capture showing the status tells an existing account from a missing one, and that capture does not exist here. |
| Codeforces | `{"found_if": "result.0.handle", "not_found_status": [400, 404]}` | needs a primitive TRACE does not have | The path 'result.0.handle' carries a list index. TRACE's _dig follows mapping keys only, so this path cannot be expressed as identifier_path. |
| Codewars | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| DEV Community | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Docker Hub | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| GitLab | `{"found_if": "0.username"}` | needs a primitive TRACE does not have | The path '0.username' carries a list index. TRACE's _dig follows mapping keys only, so this path cannot be expressed as identifier_path. |
| Gravatar | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Minecraft | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Packagist | `{"status_only": true}` | needs a captured existing/absent pair | The rule reads the status only, which maps onto html_status. TRACE refuses an html_status platform without a capture showing the status tells an existing account from a missing one, and that capture does not exist here. |
| npm | `{"found_if": "objects.0"}` | needs a primitive TRACE does not have | The path 'objects.0' carries a list index. TRACE's _dig follows mapping keys only, so this path cannot be expressed as identifier_path. |
| Lichess | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Ask Different | `{"match_field": "display_name", "items_path": "items"}` | needs a primitive TRACE does not have | The rule matches inside the list at 'items'. TRACE's json_array reads a bare list and its record_wrapper is applied to objects only, so a wrapped list has no equivalent. |
| Ask Ubuntu | `{"match_field": "display_name", "items_path": "items"}` | needs a primitive TRACE does not have | The rule matches inside the list at 'items'. TRACE's json_array reads a bare list and its record_wrapper is applied to objects only, so a wrapped list has no equivalent. |
| Bitwarden Community | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Chemistry | `{"match_field": "display_name", "items_path": "items"}` | needs a primitive TRACE does not have | The rule matches inside the list at 'items'. TRACE's json_array reads a bare list and its record_wrapper is applied to objects only, so a wrapped list has no equivalent. |
| Discourse Meta | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| English Language | `{"match_field": "display_name", "items_path": "items"}` | needs a primitive TRACE does not have | The rule matches inside the list at 'items'. TRACE's json_array reads a bare list and its record_wrapper is applied to objects only, so a wrapped list has no equivalent. |
| Gaming Q&A | `{"match_field": "display_name", "items_path": "items"}` | needs a primitive TRACE does not have | The rule matches inside the list at 'items'. TRACE's json_array reads a bare list and its record_wrapper is applied to objects only, so a wrapped list has no equivalent. |
| Let's Encrypt Community | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Mathematics | `{"match_field": "display_name", "items_path": "items"}` | needs a primitive TRACE does not have | The rule matches inside the list at 'items'. TRACE's json_array reads a bare list and its record_wrapper is applied to objects only, so a wrapped list has no equivalent. |
| Obsidian Forum | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| OpenAI Community | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Photography | `{"match_field": "display_name", "items_path": "items"}` | needs a primitive TRACE does not have | The rule matches inside the list at 'items'. TRACE's json_array reads a bare list and its record_wrapper is applied to objects only, so a wrapped list has no equivalent. |
| Physics | `{"match_field": "display_name", "items_path": "items"}` | needs a primitive TRACE does not have | The rule matches inside the list at 'items'. TRACE's json_array reads a bare list and its record_wrapper is applied to objects only, so a wrapped list has no equivalent. |
| Python Community | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Rust Users | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Server Fault | `{"match_field": "display_name", "items_path": "items"}` | needs a primitive TRACE does not have | The rule matches inside the list at 'items'. TRACE's json_array reads a bare list and its record_wrapper is applied to objects only, so a wrapped list has no equivalent. |
| Stack Overflow | `{"match_field": "display_name", "items_path": "items"}` | needs a primitive TRACE does not have | The rule matches inside the list at 'items'. TRACE's json_array reads a bare list and its record_wrapper is applied to objects only, so a wrapped list has no equivalent. |
| Super User | `{"match_field": "display_name", "items_path": "items"}` | needs a primitive TRACE does not have | The rule matches inside the list at 'items'. TRACE's json_array reads a bare list and its record_wrapper is applied to objects only, so a wrapped list has no equivalent. |
| Travel | `{"match_field": "display_name", "items_path": "items"}` | needs a primitive TRACE does not have | The rule matches inside the list at 'items'. TRACE's json_array reads a bare list and its record_wrapper is applied to objects only, so a wrapped list has no equivalent. |
| Unix & Linux | `{"match_field": "display_name", "items_path": "items"}` | needs a primitive TRACE does not have | The rule matches inside the list at 'items'. TRACE's json_array reads a bare list and its record_wrapper is applied to objects only, so a wrapped list has no equivalent. |
| Wikipedia | `{"found_if_absent": "query.users.0.missing"}` | needs a primitive TRACE does not have | The rule says 'this field is absent, so the account exists'. None of TRACE's four shapes can express a field that has to be missing. |
| n8n Community | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Bluesky | `{"not_found_status": [400, 404]}` | refused | The rule names only the statuses that mean absent, and never says what means present, so what is left is 'any other status means found' - a 200 on an error page included. |
| Duolingo | `{"found_if": "users.0.username"}` | needs a primitive TRACE does not have | The path 'users.0.username' carries a list index. TRACE's _dig follows mapping keys only, so this path cannot be expressed as identifier_path. |
| Hacker News | `{"found_if": ""}` | refused | The rule tests the whole body for truthiness. That is not an identifier, so there is no field for TRACE to compare the handle with. |
| Mastodon | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| Pixelfed | `{"not_found_status": [400, 404]}` | refused | The rule names only the statuses that mean absent, and never says what means present, so what is left is 'any other status means found' - a 200 on an error page included. |
| Kick | `(no rules: any 200 means found)` | refused | No rule: the definition treats any HTTP 200 as an existing account. TRACE refuses a shape that cannot name the account, so there is nothing to convert. |
| TikTok | `{"not_found_status": [400, 404]}` | refused | The rule names only the statuses that mean absent, and never says what means present, so what is left is 'any other status means found' - a 200 on an error page included. |

## What the converted entries still need

All 14 converted entries carry empty `policy_url`, `policy_note` and `rate_limit_note`. Those are facts about each platform's terms and tracehound never recorded them, so they are empty rather than invented. A loader that requires them will refuse every entry until they are filled in from the platform's own terms.

They are also **candidates**: TRACE enables a platform only after a capture shows one handle that exists and one that cannot. Where tracehound's rule asks whether a field is present and TRACE requires it to equal the handle, that capture is what settles it, and a field that does not carry the handle simply never gets enabled.

## Blocked, grouped by what would unblock them

- **found_if on the whole body** (1): Hacker News
- **found_if path with a list index** (4): Codeforces, GitLab, npm, Duolingo
- **found_if_absent: no such shape** (1): Wikipedia
- **match_field inside a wrapped list** (13): Ask Different, Ask Ubuntu, Chemistry, English Language, Gaming Q&A, Mathematics, Photography, Physics, Server Fault, Stack Overflow, Super User, Travel, Unix & Linux
- **no rule: any 200 means found** (16): Codewars, DEV Community, Docker Hub, Gravatar, Minecraft, Lichess, Bitwarden Community, Discourse Meta, Let's Encrypt Community, Obsidian Forum, OpenAI Community, Python Community, Rust Users, n8n Community, Mastodon, Kick
- **not_found_status alone: found is undefined** (3): Bluesky, Pixelfed, TikTok
- **status_only: needs a capture** (2): Medium, Packagist

