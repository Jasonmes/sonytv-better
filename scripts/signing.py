"""Select local Android signing material without silently replacing existing keys."""
from pathlib import Path
import os


def signing_directory(app: str) -> Path:
    override = os.environ.get("SONYTV_SIGNING_DIR")
    path = Path(override).expanduser().resolve() if override else Path(__file__).resolve().parents[1] / "private/signing"
    key = path / f"{app}.pk8"
    cert = path / f"{app}.crt"
    if key.is_file() and cert.is_file():
        return path
    if override or any((path / f"{app}.{ext}").exists() for ext in ("pem", "crt", "pk8")):
        raise FileNotFoundError(f"Missing signing pair for {app} in {path}. Refusing to replace keys.")
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    return path
