#!/usr/bin/env bash
# End-to-end TENSA API walkthrough in plain curl.
#
# Prereqs: a running server (`tensa serve --workspace <dir> --port 8000`)
# and a case file inside that workspace. A server that starts on an empty
# workspace fills it with the example cases, `ieee14_full.xlsx` among them, which
# is the case this script loads. For a workspace that already holds other files,
# add it with `tensa examples add ieee14 --workspace <dir>`, or set TENSA_CASE (below) to
# a file the workspace has.
#
# Settings, by environment variable:
#   TENSA_URL   the address `tensa serve` prints (default http://127.0.0.1:8000)
#   TENSA_CASE  the case file to load, by its name in the workspace (default ieee14_full.xlsx)
# ANDES_APP_URL and ANDES_APP_CASE, their names while the project was called ANDES App,
# still work when the new ones are not set.
set -euo pipefail

URL="${TENSA_URL:-${ANDES_APP_URL:-http://127.0.0.1:8000}}"
# The address as `tensa serve` prints it ends in a slash, and one copied from a page may end in /api.
URL="${URL%/}"
URL="${URL%/api}"
BASE="$URL/api"
CASE="${TENSA_CASE:-${ANDES_APP_CASE:-ieee14_full.xlsx}}"

# The first name of Python that starts: on Windows ``python3`` can be a shortcut to a shop.
PY=python3
python3 -c "" >/dev/null 2>&1 || PY=python
jqr() { "$PY" -c "import json,sys; print(json.load(sys.stdin)$1)" | tr -d '\r'; }

echo "# 1. Create a session"
SESSION=$(curl -sf -X POST "$BASE/sessions" | jqr "['session_id']")
echo "session_id=$SESSION"

echo "# 2. Load a case (path is relative to the server's --workspace)"
curl -sf -X POST "$BASE/sessions/$SESSION/case" \
  -H 'Content-Type: application/json' \
  -d "{\"primary_path\": \"$CASE\"}" | jqr "['state']"

echo "# 3. Add a disturbance: 3-phase fault at bus 7, t=1.0..1.1 s"
curl -sf -X POST "$BASE/sessions/$SESSION/disturbances" \
  -H 'Content-Type: application/json' \
  -d '{"disturbances": [{"kind":"fault","bus_idx":"7","tf":1.0,"tc":1.1,"xf":0.05,"rf":0.0}]}' \
  >/dev/null && echo "fault registered"

echo "# 4. Solve the power flow"
curl -sf -X POST "$BASE/sessions/$SESSION/pflow" \
  -H 'Content-Type: application/json' -d '{}' | jqr "['converged']"

echo "# 5. Run a 5-second time-domain simulation (batch, synchronous)"
curl -sf -X POST "$BASE/sessions/$SESSION/tds" \
  -H 'Content-Type: application/json' \
  -d '{"tf": 5.0}' | jqr "['converged']"

echo "# 6. Read the final operating point (first 3 bus voltages, pu)"
curl -sf "$BASE/sessions/$SESSION/operating-point" \
  | "$PY" -c "import json,sys; d=json.load(sys.stdin)['bus_voltages']; print(dict(list(d.items())[:3]))"

echo "# 7. Clean up"
curl -sf -X DELETE "$BASE/sessions/$SESSION" -o /dev/null -w '%{http_code}\n'
