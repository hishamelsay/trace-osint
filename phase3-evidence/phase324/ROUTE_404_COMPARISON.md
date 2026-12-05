# Account 404 vs route 404, same host (Phase 3.2.4)

Live capture, one request per case per platform, with the project's descriptive
User-Agent. `scripts/capture_route_404_evidence.py` writes this file; nothing here is
written by hand.

| Platform | Account 404 status | Route 404 status | Identical body | Identical leaf paths | Account body is the declared shape |
| --- | --- | --- | --- | --- | --- |
| github | 404 | 404 | no | yes | yes |
| codeberg | 404 | 404 | no | no | yes |
| devto | 404 | 404 | no | no | yes |
| dockerhub | 404 | 404 | no | no | yes |
| mastodon | 404 | 404 | no | no | yes |
| chesscom | 404 | 404 | no | no | yes |
| lichess | 404 | 404 | no | no | yes |
| mixcloud | 404 | 404 | yes | yes | yes |
| gitea | 404 | 404 | no | no | yes |

## The bodies, verbatim

### github

Account: `404` `application/json; charset=utf-8`

```
{"message":"Not Found","documentation_url":"https://docs.github.com/rest","status":"404"}
```

Route: `404` `application/json; charset=utf-8`

```
{
  "message": "Not Found",
  "documentation_url": "https://docs.github.com/rest",
  "status": "404"
}
```

### codeberg

Account: `404` `application/json;charset=utf-8`

```
{"message":"user redirect does not exist [name: zzq-trace-absent-9f3k2]","url":"https://codeberg.org/api/swagger"}

```

Route: `404` `text/plain;charset=utf-8`

```
Not found.

```

### devto

Account: `404` `application/json; charset=utf-8`

```
{"error":"not found","status":404}
```

Route: `404` `text/html; charset=UTF-8`

```
<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <title>404: Page Not Found</title>
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <style>
      :root {
        color-scheme: light;
        --ink: #0f172a;
        --ink-soft: #334155;
        --accent: #4f46e5;
        --accent-2: #22c55e;
        --accent-3: #f97316;
        --paper: #f8fafc;
        --card: #ffffff;
        --shadow: 0 20px 50px rgba(15, 23, 42, 0.15);
      }

      * {
        box-sizing: border-box;
      }

      body {
        margin: 0;
        font-family: -apple-sy
```

### dockerhub

Account: `404` `application/json`

```
{"errinfo":{"username":"zzq-trace-absent-9f3k2"},"message":"User not found"}

```

Route: `404` `text/html; charset=utf-8`

```
<!DOCTYPE html><html lang="en" style="font-size:14px" data-hydrated="false" class=""><head><meta charSet="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/><link rel="preconnect" href="https://fonts.googleapis.com"/><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin="anonymous"/><meta name="traceparent" content="00-d007fee6e847ec8516d3ff3af97b36d5-83b7cb92356a4c76-01"/><meta property="og:image" content="https://dockerstatic.com/hub-ui/cwst10gy.png"/><meta name="twitter:card" content="summary_large_image"/><link rel="preconnect" href="https://fonts.goo
```

### mastodon

Account: `404` `application/json; charset=utf-8`

```
{"error":"Record not found"}
```

Route: `404` `*/*; charset=utf-8`

```
<!DOCTYPE html>
<html data-color-scheme="auto" data-contrast="auto" lang="en">
<head>
<meta content="text/html; charset=UTF-8" http-equiv="Content-Type">
<meta charset="utf-8">
<title>The page you are looking for isn&#39;t here.
 - Mastodon</title>
<meta content="width=device-width,initial-scale=1" name="viewport">


<script src="/packs/polyfills-D4wufmFf.js" crossorigin="anonymous" type="module" integrity="sha384-KPCbyGRLCE1rZ4Qpl3tYyaxJXzhBlS1utaCtUXtAVQ0rcs2/EQCpOgnuaSqn2sS/"></script>
<script src="/packs/theme-selection-CsHSifyN.js" crossorigin="anonymous" integrity="sha384-IUsVvmu169uH0bL
```

### chesscom

Account: `404` `application/json; charset=utf-8`

```
{"code":0,"message":"User \"zzq-trace-absent-9f3k2\" not found."}
```

Route: `404` `application/json`

```
{"status":"error","message":"Resource not found.","code":9,"more_info":"https:\/\/api.chess.com\/codes#9"}
```

### lichess

Account: `404` `application/json`

```
{"error":"Not found"}
```

Route: `404` `text/html; charset=utf-8`

```
<!DOCTYPE html><html lang="en-GB" class="" style="---ui-roundness:8px;---bg-opacity:50;"><!-- Lichess is open source! See https://lichess.org/source --><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, minimum-scale=1, viewport-fit=cover"><meta http-equiv="Content-Security-Policy" content="default-src 'self'; connect-src 'self' blob: data: ws://*.lichess.org https://explorer.lichess.org https://tablebase.lichess.org; style-src 'self' 'unsafe-inline'; frame-src 'self' www.youtube.com www.youtube-nocookie.com player.twitch.tv player.vimeo.com; worker
```

### mixcloud

Account: `404` `text/javascript; charset=utf-8`

```
{
    "error": {
        "type": "ResourceNotFoundException",
        "message": "User does not exist."
    }
}
```

Route: `404` `text/javascript; charset=utf-8`

```
{
    "error": {
        "type": "ResourceNotFoundException",
        "message": "User does not exist."
    }
}
```

### gitea

Account: `404` `application/json;charset=utf-8`

```
{"message":"user not found","url":"https://gitea.com/api/swagger"}
```

Route: `404` `text/plain;charset=utf-8`

```
user not found
```

