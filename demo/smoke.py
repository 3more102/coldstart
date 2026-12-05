"""Tiny example app that reads its local config on first run."""
import json
from pathlib import Path
import sys

config = Path("demo/settings.local.json")
if not config.is_file():
    sys.exit("Missing demo/settings.local.json. Copy demo/settings.example.json first.")
data = json.loads(config.read_text())
if data.get("greeting") != "Hello from ColdStart":
    sys.exit("Unexpected greeting")
print(data["greeting"])
