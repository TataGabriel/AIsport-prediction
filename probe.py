"""Run on a machine with internet: python probe.py  (needs APISPORT_KEY in .env or environment)."""
import json, os, pathlib, urllib.request, urllib.error
here = pathlib.Path(__file__).parent
env = here / ".env"
if env.exists():
    for line in env.read_text().splitlines():
        if "=" in line: os.environ.setdefault(*line.split("=", 1))
key = os.environ.get("APISPORT_KEY") or os.environ.get("SPORTS_API_KEY")
if not key:
    raise RuntimeError("APISPORT_KEY or SPORTS_API_KEY is missing")
out = here / "samples"; out.mkdir(exist_ok=True)
for name, path in {"sports": "/api/v1/sports", "football_live": "/api/v1/football/fixtures/live",
                   "basketball_live": "/api/v1/basketball/fixtures/live"}.items():
    req = urllib.request.Request("https://api.apisport.online" + path,
                                 headers={"x-api-key": key, "User-Agent": "sandbox-probe/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            body = json.load(r)
            (out / f"{name}.json").write_text(json.dumps(body, indent=2))
            print(name, "OK", r.status, "quota left:", r.headers.get("X-Quota-Remaining"))
    except urllib.error.HTTPError as e: print(name, "FAILED HTTP", e.code)
    except Exception as e: print(name, "FAILED", type(e).__name__)
