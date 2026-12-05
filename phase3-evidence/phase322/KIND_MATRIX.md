# Target-kind planning matrix (Phase 3.2.2)

What the engine plans, per target kind, over the shipped catalog:
12 platforms enabled by default out of 13 catalog entries. Built by `scripts/build_kind_matrix.py` from the planning code itself, not written by hand.

## Catalogue wide (enabled platforms only)

| Target kind | Value used | Tasks planned | Requests that would be sent | Skipped pairs |
| --- | --- | --- | --- | --- |
| `username` | `alice` | 12 | github, gitlab, codeberg, hackernews, keybase, devto, dockerhub, mastodon, chesscom, lichess, mixcloud, gitea | 0 |
| `email` | `hisham.elsayed@example.com` | 0 | none | 12 |
| `phone` | `+201001234567` | 0 | none | 12 |

A username plan still covers all 12 enabled platforms, in catalog order: yes.

## Per platform

| Platform | Enabled by default | Declared kinds | username tasks | email tasks | phone tasks |
| --- | --- | --- | --- | --- | --- |
| `github` | yes | `username` | 1 | 0 | 0 |
| `gitlab` | yes | `username` | 1 | 0 | 0 |
| `codeberg` | yes | `username` | 1 | 0 | 0 |
| `reddit` | no | `username` | 1 | 0 | 0 |
| `hackernews` | yes | `username` | 1 | 0 | 0 |
| `keybase` | yes | `username` | 1 | 0 | 0 |
| `devto` | yes | `username` | 1 | 0 | 0 |
| `dockerhub` | yes | `username` | 1 | 0 | 0 |
| `mastodon` | yes | `username` | 1 | 0 | 0 |
| `chesscom` | yes | `username` | 1 | 0 | 0 |
| `lichess` | yes | `username` | 1 | 0 | 0 |
| `mixcloud` | yes | `username` | 1 | 0 | 0 |
| `gitea` | yes | `username` | 1 | 0 | 0 |

Every platform declares `username` and nothing else, because a username is the only
kind the shipped collectors can actually look up. An email address or a phone number
therefore produces no task against any of them: no request is built, so no value is
disclosed and no transport-only finding is recorded for it.
