#!/usr/bin/env python3
"""Store GitHub Actions secrets non-interactively. Values come from environment variables, never arguments.

Usage: SECRET_VALUE=... .venv/bin/python scripts/put_secret.py NAME
       ALERT_EXTRA="you@example.com" .venv/bin/python scripts/put_secret.py --alerts
         (--alerts sets ALERT_TO to her address from profile.json plus the extra addresses)
"""

from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from set_secret import call  # noqa: E402


def put(name: str, value: str) -> None:
    from nacl import encoding, public

    key = call("GET", "/actions/secrets/public-key")
    sealed = public.SealedBox(public.PublicKey(key["key"].encode(), encoding.Base64Encoder())).encrypt(value.encode())
    call("PUT", f"/actions/secrets/{name}", {"encrypted_value": base64.b64encode(sealed).decode(), "key_id": key["key_id"]})
    print(f"{name} saved as a GitHub secret.")


def main() -> None:
    if sys.argv[1:] == ["--alerts"]:
        profile = json.loads((Path(__file__).resolve().parent.parent / "profile.json").read_text())
        addresses = [profile["identity"]["email"]] + [a.strip() for a in os.environ.get("ALERT_EXTRA", "").split(",") if a.strip()]
        put("ALERT_TO", ",".join(addresses))
        print(f"Alerts go to {len(addresses)} address(es).")
        return
    value = os.environ.get("SECRET_VALUE", "").strip()
    if not value:
        raise SystemExit("Set SECRET_VALUE.")
    put(sys.argv[1], value)


if __name__ == "__main__":
    main()
