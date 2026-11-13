"""Подготовить локальную конфигурацию и RSA-ключи, сохранив существующие секреты."""
import secrets
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[1]
env_path = ROOT / "labs/.env"
example = ROOT / "labs/.env.example"
text = env_path.read_text(encoding="utf-8-sig") if env_path.exists() else example.read_text(encoding="utf-8-sig")
values = dict(line.split("=", 1) for line in text.splitlines() if line and not line.startswith("#"))
for name in ("JWT_SECRET", "ANALYTICS_PASSWORD"):
    if not values.get(name) or "замени" in values[name]:
        values[name] = secrets.token_urlsafe(48 if name == "JWT_SECRET" else 18)
env_path.write_text("\n".join(f"{k}={v}" for k, v in values.items()) + "\n", encoding="utf-8")

keys_dir = ROOT / "labs/secrets"
keys_dir.mkdir(exist_ok=True)
private_path = keys_dir / "service_private.pem"
public_path = keys_dir / "service_public.pem"
if private_path.exists():
    private = serialization.load_pem_private_key(private_path.read_bytes(), password=None)
else:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_path.write_bytes(private.private_bytes(serialization.Encoding.PEM,
                             serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    private_path.chmod(0o600)
public_path.write_bytes(private.public_key().public_bytes(serialization.Encoding.PEM,
                        serialization.PublicFormat.SubjectPublicKeyInfo))
print("Локальная .env и RSA-ключи Gateway/Lab1 готовы. Значения секретов не выводятся.")
