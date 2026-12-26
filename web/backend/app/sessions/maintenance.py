"""Developer PIN provisioning and disabled power capability projection."""
import getpass
import hmac
import json
import os
import secrets

from fastapi import Request

from app.sessions.preview import (
    DEVELOPER_PIN_FILE, PIN_FILE, PreviewAccess,
    pin_hash, read_verifier, valid_pin,
)

def provision_developer() -> None:
    if DEVELOPER_PIN_FILE.exists():
        raise SystemExit("Developer PIN already provisioned; not overwritten.")
    pin = getpass.getpass("Separate six-digit Developer PIN: ")
    if not valid_pin(pin) or pin != getpass.getpass("Repeat Developer PIN: "):
        raise SystemExit("Invalid PIN or confirmation.")
    salt, expected = read_verifier(PIN_FILE)
    if hmac.compare_digest(pin_hash(pin, salt), expected):
        raise SystemExit("Developer PIN must differ from Preview PIN.")
    salt = secrets.token_bytes(16)
    DEVELOPER_PIN_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(DEVELOPER_PIN_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as file:
        json.dump({"salt": salt.hex(), "hash": pin_hash(pin, salt).hex()}, file)
    print("Developer PIN provisioned.")


class DeveloperMaintenance:
    """Compatibility status/denial only until authorized SCH power executor."""

    def status(self, request: Request, access: PreviewAccess):
        return access.response("DISABLED")

    async def authorize(self, request: Request, access: PreviewAccess):
        return access.response("FORBIDDEN", 403)

    async def power(self, request: Request, access: PreviewAccess):
        return access.response("FORBIDDEN", 403)


if __name__ == "__main__":
    provision_developer()
