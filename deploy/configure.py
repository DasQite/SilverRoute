"""Создать локальный .env для Docker без заранее заданных секретов."""

import re, secrets, sys
from pathlib import Path

if len(sys.argv) != 2 or not re.fullmatch(r"[A-Za-z0-9.-]+", sys.argv[1]):
    sys.exit("Передайте имя хоста без протокола, например localhost.")
root = Path(__file__).resolve().parents[1]
env = root / ".env"
if env.exists():
    sys.exit(".env уже существует. Проверьте его вручную.")
config = (root / ".env.example").read_text(encoding="utf-8")
config = config.replace(
    "SECRET_KEY=", "SECRET_KEY=" + secrets.token_urlsafe(55)
).replace("DB_PASSWORD=", "DB_PASSWORD=" + secrets.token_urlsafe(30))
config = config.replace(
    "ALLOWED_HOSTS=localhost,127.0.0.1", "ALLOWED_HOSTS=" + sys.argv[1]
).replace("DOMAIN=localhost", "DOMAIN=" + sys.argv[1])
env.write_text(config, encoding="utf-8")
env.chmod(0o600)
print("Создан .env для HTTPS.")
