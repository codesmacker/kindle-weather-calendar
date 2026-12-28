"""Shared calendar record format and interface language."""
import hashlib
import os
from datetime import date, time

EN = os.getenv("LANGUAGE_UI", "en") == "en"
def tr(de, en):
    return en if EN else de

def key(line):
    return hashlib.sha256(line.encode("utf-8")).hexdigest()

def parse_line(line):
    try:
        stamp, title = line.split("|", 1)
        parts = stamp.strip().replace("T"," ").split()
        if len(parts) not in (1, 2):
            return None
        day = date.fromisoformat(parts[0]).isoformat()
        hm = time.fromisoformat(parts[1]).strftime("%H:%M") if len(parts) == 2 else ""
        person = ""
        for name in ("Frau","Mann"):
            prefix = "@PW4:" + name + "|"
            if title.startswith(prefix):
                person, title = name, title[len(prefix):]
                break
        if not title.strip():
            return None
        return {"id": key(line), "date": day, "time": hm, "person":person, "title": title.strip()}
    except ValueError:
        return None
