"""Arma y firma latest.json, lo que lee la app para actualizarse. Uso: firmar.py <carpeta con el instalador> <versión>

La clave privada llega en ORBWISP_UPDATER_KEY (PEM). Si se pierde, las instalaciones existentes no podrán actualizarse."""
import base64
import hashlib
import json
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.serialization import load_pem_private_key

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from claude_live import __version__
from claude_live.update import filename, verify


def sign(installer, version, key):
    data = installer.read_bytes()
    payload = json.dumps({"version": version, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    return json.dumps({"payload": payload, "signature": base64.b64encode(key.sign(payload.encode())).decode()}, indent=1) + "\n"


if __name__ == "__main__":
    folder, version = Path(sys.argv[1]), sys.argv[2]
    if version != __version__:
        sys.exit(f"la etiqueta dice {version} y el código {__version__}")
    text = sign(folder / filename(version), version, load_pem_private_key(os.environ["ORBWISP_UPDATER_KEY"].encode(), None))
    verify(text)  # con la clave pública que lleva la app
    (folder / "latest.json").write_text(text)
    print("latest.json firmado:", version)
