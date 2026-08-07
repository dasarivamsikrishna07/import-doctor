"""Generate signing keys and issue licence keys to customers.

This is vendor-side tooling. It never ships in the installer, and the private key it creates must
never enter the repository.

Create a signing key once:

    python tools/issue_license.py --new-key

That prints a public key to paste into ``PUBLIC_KEYS`` in
``src/importdoctor/infrastructure/licensing/validator.py`` and writes the private half to a file
you keep somewhere safe.

Then issue a licence per customer:

    python tools/issue_license.py --private signing-key.pem --customer "Acme Ltd" --edition pro
    python tools/issue_license.py --private signing-key.pem --customer "Acme Ltd" --trial 14

The key string it prints is what you email. The customer pastes it into
Preferences → Activate licence. No server is contacted at any point.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import time
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from importdoctor.infrastructure.licensing.validator import canonical_payload

_SECONDS_PER_DAY = 86_400


def new_key(key_id: str, out: Path) -> None:
    """Create an Ed25519 signing key: private half to disk, public half to the screen."""
    private = Ed25519PrivateKey.generate()
    out.write_bytes(
        private.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    public_raw = private.public_key().public_bytes(
        encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw
    )
    print(f"private key written to {out}  — KEEP THIS SECRET, never commit it")
    print("\nPaste this into PUBLIC_KEYS in validator.py:\n")
    print(f'    "{key_id}": "{base64.b64encode(public_raw).decode()}",')


def issue(
    private_path: Path,
    key_id: str,
    customer: str,
    edition: str,
    trial_days: int | None,
    features: list[str],
) -> str:
    """Sign a licence payload and return the key string to send to the customer."""
    private = serialization.load_pem_private_key(private_path.read_bytes(), password=None)
    if not isinstance(private, Ed25519PrivateKey):
        raise SystemExit(f"{private_path} is not an Ed25519 private key")

    payload: dict[str, object] = {
        "edition": edition,
        "type": "trial" if trial_days else "perpetual",
        "customer": customer,
        "issued_at": int(time.time()),
        "trial_expires_at": (
            int(time.time() + trial_days * _SECONDS_PER_DAY) if trial_days else None
        ),
        "features": features,
    }
    signature = private.sign(canonical_payload(payload))
    envelope = {
        "payload": payload,
        "signature": "ed25519:" + base64.b64encode(signature).decode(),
        "key_id": key_id,
    }
    return base64.b64encode(json.dumps(envelope, sort_keys=True).encode()).decode()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--new-key", action="store_true", help="generate a signing key and exit")
    parser.add_argument("--key-id", default="license-key-2026")
    parser.add_argument("--out", type=Path, default=Path("signing-key.pem"))
    parser.add_argument("--private", type=Path, help="signing key used to issue a licence")
    parser.add_argument("--customer", default="")
    parser.add_argument("--edition", default="pro", choices=["pro", "enterprise"])
    parser.add_argument("--trial", type=int, help="issue a trial of N days instead of perpetual")
    parser.add_argument("--feature", action="append", default=[], help="extra feature flag")
    args = parser.parse_args()

    if args.new_key:
        new_key(args.key_id, args.out)
        return
    if not args.private or not args.customer:
        parser.error("--private and --customer are required to issue a licence")

    key = issue(args.private, args.key_id, args.customer, args.edition, args.trial, args.feature)
    kind = f"{args.trial}-day trial" if args.trial else "perpetual"
    print(f"{args.edition.title()} {kind} licence for {args.customer}\n")
    print(key)


if __name__ == "__main__":
    main()
