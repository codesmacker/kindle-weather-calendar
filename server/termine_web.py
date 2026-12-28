#!/usr/bin/env python3
"""Local calendar editor for the Kindle weather display."""
import base64
import hmac
import html
import os
import secrets
import tempfile
import threading
from datetime import date, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from station_common import key, parse_line, tr

def person_label(name):
    if not name:
        return tr("Ohne Zuordnung","Unassigned")
    return tr(name, {"Frau": "Woman", "Mann": "Man"}[name])

FILE = Path(os.environ.get("TERMINE_FILE", "/data/termine.txt"))
PORT = int(os.environ.get("PORT", "8080"))
TOKEN = secrets.token_urlsafe(32)
LOCK = threading.Lock()

def esc(value):
    return html.escape(str(value), quote=True)

def read_lines():
    try:
        return FILE.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return []

def write_lines(lines):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".termine-", dir=FILE.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
            out.write("\n".join(lines) + ("\n" if lines else ""))
            out.flush()
            os.fsync(out.fileno())
        os.chmod(name, (FILE.stat().st_mode & 0o777) if FILE.exists() else 0o644)
        os.replace(name, FILE)
    finally:
        if os.path.exists(name):
            os.unlink(name)

def update(action, original, day, hm, title, person):
    if action not in ("add", "edit", "delete"):
        raise ValueError(tr("Unbekannte Aktion.","Unknown action."))
    with LOCK:
        lines = read_lines()
        if action != "add":
            indices = [i for i, line in enumerate(lines) if key(line) == original and parse_line(line)]
            if len(indices) != 1:
                raise ValueError(tr("Der Termin wurde inzwischen geändert. Bitte Seite neu laden.","This event has changed. Reload the page."))
        if action == "delete":
            del lines[indices[0]]
        else:
            if person not in ("Frau","Mann"):
                raise ValueError(tr("Bitte Frau oder Mann auswählen.","Select a person."))
            title = title.strip()
            if not title or len(title) > 100 or len(title.splitlines()) != 1:
                raise ValueError(tr("Bitte einen Titel mit 1 bis 100 Zeichen eingeben.","Enter a title of 1 to 100 characters."))
            try:
                day = date.fromisoformat(day).isoformat()
                hm = time.fromisoformat(hm).strftime("%H:%M") if hm else ""
            except ValueError:
                raise ValueError(tr("Bitte ein gültiges Datum und eine gültige Uhrzeit wählen.","Enter a valid date and time."))
            new = day + (" " + hm if hm else "") + "|@PW4:" + person + "|" + title
            if any(line == new and (action != "edit" or i != indices[0]) for i, line in enumerate(lines)):
                raise ValueError(tr("Dieser Termin existiert bereits.","This event already exists."))
            if action == "edit":
                lines[indices[0]] = new
            else:
                lines.append(new)
        write_lines(lines)

PORTRAITS = {name:base64.b64encode((Path(__file__).parent/"assets"/(name+".png")).read_bytes()).decode() for name in ("Frau","Mann")}
def options(item):
    return "".join('<label class="choice"><input type="radio" name="person" value="'+name+'" required '+('checked' if item.get("person")==name else '')+'><img alt="" width="46" height="46" src="data:image/png;base64,'+PORTRAITS[name]+'">'+person_label(name)+'</label>' for name in ("Frau","Mann"))
CSS = """
*{box-sizing:border-box}body{margin:0;background:#f3f5f2;color:#232b25;font:16px/1.5 system-ui,sans-serif}
main{max-width:760px;margin:0 auto;padding:32px 18px 48px}header{margin-bottom:26px}
.eyebrow{font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:#46664e;font-weight:700}
h1{font-size:clamp(28px,6vw,40px);margin:5px 0 2px;letter-spacing:-.04em}h2{font-size:19px;margin:0 0 16px}
p{margin:5px 0 15px;color:#536258}.panel{background:#fff;border:1px solid #dfe5dd;border-radius:16px;padding:22px;margin-bottom:20px;box-shadow:0 3px 12px #253c2510}
label{display:block;font-weight:600;font-size:14px;margin-bottom:6px}.fields{display:grid;grid-template-columns:1fr 1fr;gap:12px}
input{display:block;width:100%;min-width:0;background:#fafbf9;border:1px solid #bac8ba;border-radius:9px;padding:11px;font:inherit;color:inherit;margin-bottom:14px}
button,.button{border:0;border-radius:9px;background:#315c41;color:white;padding:11px 16px;cursor:pointer;font:600 14px system-ui;text-decoration:none;display:inline-block}
.secondary{background:#eef1ee;color:#314638}.danger{background:#a13737}.actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.item{border-top:1px solid #e4e9e3;padding:15px 0;display:flex;justify-content:space-between;align-items:center;gap:12px}
.item:first-of-type{border-top:0}.date{font-size:13px;font-weight:600;color:#46664e}.title{font-weight:600;font-size:17px;overflow-wrap:anywhere}
.notice{background:#e8f4e9;padding:12px;border-radius:9px;margin-bottom:14px}.error{background:#fde9e8;color:#8c2525}.muted{color:#65736b;font-size:13px}
@media(max-width:480px){main{padding:22px 12px}.panel{padding:16px}.item{align-items:flex-start;flex-direction:column}.fields{gap:8px}}
.choice{display:flex;align-items:center;justify-content:center;gap:8px;cursor:pointer;background:white;border:2px solid #dfe5dd;border-radius:12px;padding:7px 2px;margin:0 0 16px}
.choice:has(:checked){border-color:#315c41;background:#ebf4eb}.choice input{margin:0;width:16px;accent-color:#315c41}.choice img{border-radius:50%}
@media(max-width:390px){.choice img{width:32px;height:32px}.choice{gap:4px}}
"""
def page(query, error=""):
    with LOCK:
        entries = [item for line in read_lines() if (item := parse_line(line))]
    entries.sort(key=lambda i: (i["date"], i["time"], i["title"].casefold()))
    edit = next((i for i in entries if i["id"] == query.get("edit", [""])[0]), None)
    delete = next((i for i in entries if i["id"] == query.get("delete", [""])[0]), None)
    item = edit or {"id":"", "date":date.today().isoformat(), "time":"", "title":""}
    token = f'<input type="hidden" name="token" value="{TOKEN}">'
    notice = f'<div class="notice error" role="alert">{esc(error)}</div>' if error else ""
    if query.get("saved") and not error:
        notice = f'<div class="notice" role="status">{tr("Änderung gespeichert.","Changes saved.")}</div>'
    confirm = ""
    if delete:
        confirm = f'''<section class="panel"><h2>{tr("Termin löschen?","Delete event?")}</h2><p>{esc(delete["title"])} · {person_label(delete["person"])}</p>
          <form method="post" action="/" class="actions">{token}<input type="hidden" name="action" value="delete">
          <input type="hidden" name="original" value="{delete["id"]}"><button class="danger">{tr("Endgültig löschen","Delete permanently")}</button>
          <a class="button secondary" href="/">{tr("Abbrechen","Cancel")}</a></form></section>'''
    rows = []
    for e in entries:
        day = date.fromisoformat(e["date"]).strftime(tr("%d.%m.%Y","%Y-%m-%d"))
        label = f"{day} · {e['time'] or tr('Ganztägig','All day')}"
        rows.append(f'''<div class="item"><div><div class="date">{esc(label)} · {person_label(e["person"])}</div>
          <div class="title">{esc(e["title"])}</div></div><div class="actions">
          <a class="button secondary" href="/?edit={e["id"]}">{tr("Bearbeiten","Edit")}</a>
          <a class="button secondary" href="/?delete={e["id"]}">{tr("Löschen","Delete")}</a></div></div>''')
    cancel_link = '<a class="button secondary" href="/">'+tr("Abbrechen","Cancel")+'</a>' if edit else ""
    contents = ''.join(rows) or '<p>'+tr("Es sind noch keine Termine eingetragen.","No events yet.")+'</p>'
    return f'''<!doctype html><html lang="{tr('de','en')}"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>{tr("Familien-Termine","Family calendar")}</title>
    <style>{CSS}</style></head><body><main><header><div class="eyebrow">{tr("Kindle-Wetterstation","Kindle weather station")}</div>
    <h1>{tr("Familien-Termine","Family calendar")}</h1><p>{tr("Gemeinsame wichtige Termine für eure Wetterstation.","Shared events for your weather display.")}</p></header>
    {notice}{confirm}<section class="panel"><h2>{tr("Termin bearbeiten","Edit event") if edit else tr("Neuen Termin hinzufügen","New event")}</h2>
    <form method="post" action="/">{token}<input type="hidden" name="action" value="{"edit" if edit else "add"}">
    <input type="hidden" name="original" value="{esc(item["id"])}">
    <div class="fields"><div><label for="date">{tr("Datum","Date")}</label>
    <input id="date" name="date" type="date" value="{esc(item["date"])}" required></div>
    <div><label for="time">{tr("Uhrzeit (optional)","Time (optional)")}</label><input id="time" name="time" type="time" value="{esc(item["time"])}"></div></div>
    <label>{tr("Für wen?","Who is it for?")}</label><div class="fields">{options(item)}</div>
    <label for="title">{tr("Termin","Event")}</label><input id="title" name="title" maxlength="100" placeholder="{tr("z. B. Zahnarzt, Geburtstag","e.g. dentist, birthday")}" value="{esc(item["title"])}" required>
    <div class="actions"><button type="submit">{tr("Änderung speichern","Save changes") if edit else tr("Termin hinzufügen","Add event")}</button>
    {cancel_link}</div></form></section>
    <section class="panel"><h2>{tr("Gespeicherte Termine","Saved events")} ({len(entries)})</h2>
    {contents}
    <p class="muted">{tr("Die Wetterstation zeigt bis zu sieben kommende Termine. Vergangene Termine bleiben hier bearbeitbar.","The display shows up to seven upcoming events. You can still edit past events here.")}</p>
    </section></main></body></html>'''

class Handler(BaseHTTPRequestHandler):
    def send_page(self, query=None, error="", status=200):
        body = page(query or {}, error).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'none'; img-src data:; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path != "/":
            self.send_error(404)
            return
        self.send_page(parse_qs(parsed.query))
    def do_POST(self):
        if urlsplit(self.path).path != "/":
            self.send_error(404)
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = 0
        if not 0 < n <= 8192 or not self.headers.get("Content-Type","").startswith("application/x-www-form-urlencoded"):
            self.send_error(400)
            return
        form = parse_qs(self.rfile.read(n).decode("utf-8", errors="replace"), keep_blank_values=True)
        get = lambda k: form.get(k, [""])[0]
        if not hmac.compare_digest(get("token").encode(), TOKEN.encode()):
            self.send_page(error=tr("Sitzung abgelaufen. Bitte Seite neu laden.","Session expired. Reload the page."), status=403)
            return
        try:
            update(get("action"),get("original"),get("date"),get("time"),get("title"),get("person"))
        except ValueError as exc:
            self.send_page(error=str(exc), status=400)
            return
        except OSError:
            self.send_page(error=tr("Die Termindatei konnte nicht gespeichert werden. Bitte Serverprotokoll prüfen.","Could not save the calendar. Check the server logs."), status=500)
            return
        self.send_response(303)
        self.send_header("Location","/?saved=1")
        self.send_header("Cache-Control","no-store")
        self.end_headers()

if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
