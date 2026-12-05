"""Phase 0 capability probe: DNS/MX checks and phone metadata (offline)."""
import json, time, dns.resolver, phonenumbers
from phonenumbers import carrier, geocoder, timezone as pn_tz

out = {}
res = dns.resolver.Resolver()
res.timeout, res.lifetime = 4.0, 6.0
for domain in ["gmail.com", "proton.me", "this-domain-should-not-exist-trace-xyz.invalid"]:
    rec = {}
    for rtype in ["MX", "TXT"]:
        t = time.time()
        try:
            ans = res.resolve(domain, rtype)
            vals = [r.to_text()[:120] for r in ans]
            rec[rtype] = {"ok": True, "count": len(vals), "sample": vals[:3], "seconds": round(time.time()-t, 2)}
        except Exception as e:
            rec[rtype] = {"ok": False, "error": type(e).__name__, "seconds": round(time.time()-t, 2)}
    out[domain] = rec

phone = {}
for raw, region in [("+14155552671", None), ("+201001234567", None), ("01001234567", "EG"), ("12", None)]:
    try:
        n = phonenumbers.parse(raw, region)
        phone[f"{raw}|{region}"] = {
            "valid": phonenumbers.is_valid_number(n),
            "possible": phonenumbers.is_possible_number(n),
            "e164": phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.E164),
            "region": phonenumbers.region_code_for_number(n),
            "carrier": carrier.name_for_number(n, "en") or "",
            "geo": geocoder.description_for_number(n, "en") or "",
            "tz": list(pn_tz.time_zones_for_number(n)),
            "line_type": str(phonenumbers.number_type(n)),
        }
    except Exception as e:
        phone[f"{raw}|{region}"] = {"error": type(e).__name__, "detail": str(e)}

print(json.dumps({"dns": out, "phone": phone}, indent=2, default=str))
