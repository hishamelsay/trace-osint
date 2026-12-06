# WhatsMyName sample: 30 sites, two halves each

Existing handle: the first `known` handle the WhatsMyName entry publishes as its own
fixture. Impossible handle: `zzq9x4k2m7p1v8t3w6y0`. One request per handle, no
retries, 0.4 s between requests, one egress address, 2026-12-06.

| Verdict | Count |
|---|---|
| status signal only | 16 |
| could not verify (403) | 8 |
| no clean signal | 5 |
| could not verify (no answer) | 1 |

| Site | Existing | Impossible | Verdict |
|---|---|---|---|
| 247sports | None | 200 | could not verify (no answer) |
| 35photo | 200 | 404 | status signal only |
| 3dtoday | 200 | 404 | status signal only |
| 7cup | 403 | 403 | could not verify (403) |
| 7dach | 200 | 404 | status signal only |
| ACF | 403 | 403 | could not verify (403) |
| AdmireMe.VIP | 404 | 404 | no clean signal |
| adultism | 403 | 403 | could not verify (403) |
| ADVFN | 403 | 403 | could not verify (403) |
| alik | 200 | 404 | status signal only |
| Alura | 200 | 200 | no clean signal |
| Ameblo | 200 | 404 | status signal only |
| AmericanThinker | 200 | 404 | status signal only |
| Aparat | 200 | 404 | status signal only |
| Apex Legends | 403 | 403 | could not verify (403) |
| appian Community | 200 | 200 | no clean signal |
| Arch Linux GitLab | 200 | 200 | no clean signal |
| Arduino (Forum) | 200 | 404 | status signal only |
| Arduino (Project Hub) | 200 | 200 | no clean signal |
| ArmorGames | 403 | 403 | could not verify (403) |
| Arsmate | 200 | 404 | status signal only |
| Artbreeder | 200 | 404 | status signal only |
| ArtStation | 200 | 404 | status signal only |
| asciinema | 200 | 404 | status signal only |
| au.ru | 200 | 404 | status signal only |
| Audiojungle | 200 | 404 | status signal only |
| babepedia | 403 | 403 | could not verify (403) |
| BabyPips | 403 | 403 | could not verify (403) |
| Bandcamp | 200 | 404 | status signal only |
| Bandlab | 200 | 404 | status signal only |

`status signal only` means the two answers differ the way a discriminator has to:
the existing handle did not answer 404 and the impossible one did. That is the
capture TRACE's status-only shape requires, and it is what the import records.

`could not verify (403)` is not an absence and not a presence: the site refused to
answer, so it does not count either way.
