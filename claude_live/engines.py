"""Las IA instaladas en la PC: qué modelos y esfuerzos ofrecen, sus sesiones, y cómo charlar con cada una.

Claude Code usa su modo stream-json (brain.py); Codex, `app-server`; el resto, el protocolo ACP.
Los catálogos salen siempre de cada programa: acá no hay listas escritas a mano."""
import datetime
import glob
import json
import os
import shutil
import subprocess
import threading
import time

from .brain import VOICE_PROMPT, Brain, clean_env
from .i18n import tr
from .rpc import Rpc, RpcError
from .system import CACHE, QUIET, TEXT, program

PROBE_DIR = os.path.join(CACHE, "consulta")  # carpeta vacía donde se abren las sesiones de consulta
INFO = {"name": "claude-live", "version": "1"}
# clave: (nombre, ejecutable, argumentos, logo)
CLIS = {
    "claude": ("Claude Code", "claude", [], "claude"),
    "codex": ("Codex", "codex", ["app-server"], "codex"),
    "agy": ("Antigravity", "agy", ["acp"], "antigravity"),
    "opencode": ("OpenCode", "opencode", ["acp"], "opencode"),
    "copilot": ("Copilot", "copilot", ["--acp"], "copilot"),
    "gemini": ("Gemini CLI", "gemini", ["--acp"], "gemini"),
    "grok": ("Grok", "grok", ["agent", "stdio"], "grok"),
}
# Comprobado: las demás respetan permisos ya dados en su propia configuración y pueden actuar sin preguntar.
ALWAYS_ASK = {"claude", "copilot"}
EFFORTS = {"none": tr("sin esfuerzo"), "default": tr("automático"), "minimal": tr("mínimo"), "low": tr("bajo"), "medium": tr("medio"),
           "high": tr("alto"), "xhigh": tr("muy alto"), "max": tr("máximo"), "ultra": "ultra", "persistent": tr("persistente")}


def installed():
    return [k for k, c in CLIS.items() if shutil.which(c[1])]


def spawn(cli, cwd, **on):
    _, exe, args, _ = CLIS[cli]
    return Rpc([*program(exe), *args], cwd, **on)


def acp_hello(rpc):
    return rpc.call("initialize", {"protocolVersion": 1, "clientInfo": INFO, "clientCapabilities": {
        "fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}})


def option(options, category):
    """Una opción de sesión ACP por categoría (model, thought_level, mode…)."""
    return next((o for o in options or [] if o.get("category") == category and o.get("type") == "select"), None)


def choices(opt):
    """Aplana las opciones, que pueden venir agrupadas: [(valor, nombre)] sin repetidos."""
    out = {}
    for o in (opt or {}).get("options", []):
        for x in o.get("options", [o]):
            if "value" in x:
                out.setdefault(x["value"], x.get("name") or x["value"])
    return list(out.items())


def parse_acp_models(options):
    level = option(options, "thought_level")
    efforts = [v for v, _ in choices(level)]
    out = []
    for value, name in choices(option(options, "model")):
        group, _, short = name.partition(" / ")
        out.append({"id": value, "name": short or name, "group": group if short else "", "efforts": None})
    return out, efforts


def when(value):
    """Fecha en segundos, venga en ISO, en segundos o en milisegundos."""
    if isinstance(value, (int, float)):
        return value / 1000 if value > 1e11 else value
    try:
        return datetime.datetime.fromisoformat(str(value)).timestamp()
    except ValueError:
        return 0


# --- consultas: catálogo y sesiones, sin mandar ningún mensaje

class Consult:
    """Un programa abierto sólo para preguntarle cosas. Todo bloquea: usar desde otro hilo."""

    def __init__(self, cli, root=None):
        self.root = root
        self.cli, self.rpc, self.sid, self.caps, self.seen = cli, None, None, {}, []
        self.lock = threading.Lock()
        os.makedirs(PROBE_DIR, exist_ok=True)

    def _open(self):
        if self.rpc and not self.rpc.closed:
            return
        self.sid = None
        self.rpc = spawn(self.cli, PROBE_DIR, on_notify=self._notify)
        if self.cli == "codex":
            self.rpc.call("initialize", {"clientInfo": INFO})
            self.rpc.notify("initialized")
        else:
            self.caps = acp_hello(self.rpc).get("agentCapabilities", {})

    def _notify(self, method, p):
        if method == "session/update":
            self.seen.append(p.get("update", {}))

    def models(self):
        with self.lock:
            if self.cli == "claude":
                return claude_models(self.root)
            self._open()
            if self.cli == "codex":
                return [{"id": m["id"], "name": m["displayName"], "group": "",
                         "efforts": [e["reasoningEffort"] for e in m["supportedReasoningEfforts"]]}
                        for m in self.rpc.call("model/list", {})["data"] if not m.get("hidden")]
            new = self.rpc.call("session/new", {"cwd": PROBE_DIR, "mcpServers": []}, 60)
            self.sid = new["sessionId"]
            found, efforts = parse_acp_models(new.get("configOptions"))
            current = (option(new.get("configOptions"), "model") or {}).get("currentValue")
            for m in found:
                if m["id"] == current or not efforts and len(found) < 2:
                    m["efforts"] = efforts
            return found

    def efforts(self, model):
        """Los esfuerzos dependen del modelo: ACP los informa recién al elegirlo."""
        with self.lock:
            self._open()
            if not self.sid:
                self.sid = self.rpc.call("session/new", {"cwd": PROBE_DIR, "mcpServers": []}, 60)["sessionId"]
            r = self.rpc.call("session/set_config_option", {"sessionId": self.sid, "configId": "model", "value": model})
            return parse_acp_models(r.get("configOptions"))[1]

    def sessions(self):
        """[{id, title, cwd, when, resumable}] de la más nueva a la más vieja."""
        with self.lock:
            if self.cli == "claude":
                return claude_sessions(root=self.root)
            self._open()
            if self.cli == "codex":
                rows = [{"id": t["id"], "title": t.get("name") or t.get("preview") or "", "cwd": t.get("cwd") or "",
                         "when": when(t.get("updatedAt") or 0)} for t in self.rpc.call("thread/list", {"limit": 60})["data"]]
            else:
                if "list" not in self.caps.get("sessionCapabilities", {}):
                    raise RpcError(tr("Esta IA no deja listar sus sesiones."))
                rows = [{"id": s["sessionId"], "title": s.get("title") or "", "cwd": s.get("cwd") or "",
                         "when": when(s.get("updatedAt") or 0)} for s in self.rpc.call("session/list", {})["sessions"]]
            rows = [{**r, "resumable": True} for r in rows if r["cwd"] != PROBE_DIR]
            return sorted(rows, key=lambda r: -r["when"])[:200]

    def read(self, row):
        """La charla de una sesión: [(quién, texto)]."""
        with self.lock:
            if self.cli == "claude":
                return claude_read(row["path"])
            self._open()
            if self.cli == "codex":
                return codex_talk(self.rpc.call("thread/read", {"threadId": row["id"], "includeTurns": True})["thread"])
            self.seen = []
            try:
                self.rpc.call("session/load", {"sessionId": row["id"], "cwd": row["cwd"] or PROBE_DIR, "mcpServers": []}, 60)
            except RpcError:
                if os.path.isdir(row["cwd"]):
                    raise
                # La carpeta ya no existe: algunas aceptan abrirla desde otra.
                self.rpc.call("session/load", {"sessionId": row["id"], "cwd": PROBE_DIR, "mcpServers": []}, 60)
            time.sleep(0.3)  # algunos mandan los últimos mensajes después de contestar
            return acp_talk(self.seen)

    def close(self):
        if self.rpc and not self.rpc.closed:
            if self.sid and "delete" in self.caps.get("sessionCapabilities", {}):
                try:  # no dejar sesiones vacías en el historial del usuario
                    self.rpc.call("session/delete", {"sessionId": self.sid}, 4)
                except RpcError:
                    pass
            self.rpc.stop()
        self.rpc = self.sid = None


def claude_models(root=None):
    p = subprocess.Popen([*program("claude"), "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                          "--strict-mcp-config", "--no-session-persistence"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, cwd=PROBE_DIR, env=clean_env(root), **TEXT, **QUIET)
    timer = threading.Timer(40, p.kill)
    timer.start()
    try:
        p.stdin.write(json.dumps({"type": "control_request", "request_id": "m", "request": {"subtype": "initialize"}}) + "\n")
        p.stdin.flush()
        for line in p.stdout:
            d = json.loads(line)
            if d.get("type") == "control_response":
                return [{"id": m["value"], "name": m["displayName"], "group": tr("Anteriores") if m.get("overflow") else "",
                         "efforts": m.get("supportedEffortLevels") or []}
                        for m in d["response"]["response"]["models"] if m["value"] != "default"]
        raise RpcError(tr("Claude Code no contestó."))
    finally:
        timer.cancel()
        p.kill()


def claude_root():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")


def merge(rows):
    """Junta pedazos seguidos de la misma voz."""
    out = []
    for who, text in rows:
        if not text.strip():
            continue
        if out and out[-1][0] == who:
            out[-1] = (who, out[-1][1] + text)
        else:
            out.append((who, text))
    return [(w, t.strip()) for w, t in out]


def claude_text(d):
    """El texto dicho en una línea del historial de Claude, o ''."""
    if d.get("type") not in ("user", "assistant") or d.get("isSidechain") or d.get("isMeta"):
        return ""
    c = d.get("message", {}).get("content", "")
    if not isinstance(c, str):
        c = "\n".join(b["text"] for b in c if b.get("type") == "text")
    return "" if c.lstrip().startswith(("<", "[Image: source")) else c.split("\n\n[Pantalla:")[0]


def _lines(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict):
                yield d


def claude_sessions(limit=60, root=None):
    base = os.path.realpath(root or claude_root())
    files = sorted({os.path.realpath(f) for f in glob.glob(os.path.join(glob.escape(base), "projects", "*", "*.jsonl"))
                    if os.path.realpath(f).startswith(base + os.sep)},
                   key=os.path.getmtime, reverse=True)
    out = []
    for path in files[:limit]:
        title = cwd = first = ""
        for i, d in enumerate(_lines(path)):
            cwd = cwd or d.get("cwd") or ""
            title = d.get("customTitle") or d.get("aiTitle") or d.get("summary") or title
            first = first or (claude_text(d) if d.get("type") == "user" else "")
            if i > 400 and first and cwd:
                break
        if first and os.path.realpath(cwd or "/") != os.path.realpath(PROBE_DIR):
            out.append({"id": os.path.basename(path)[:-6], "title": str(title or first), "cwd": cwd, "path": path,
                        "when": os.path.getmtime(path), "resumable": True})
    return out


def claude_read(path):
    rows = [("vos" if d["type"] == "user" else "claude", t + "\n\n") for d in _lines(path) if (t := claude_text(d))]
    return merge(rows)


def codex_talk(thread):
    rows = []
    for turn in thread.get("turns", []):
        for it in turn.get("items", []):
            if it["type"] == "userMessage":
                rows.append(("vos", "\n".join(c.get("text", "") for c in it["content"] if c["type"] == "text") + "\n\n"))
            elif it["type"] == "agentMessage":
                rows.append(("claude", it["text"] + "\n\n"))
    return merge([r for r in rows if not r[1].lstrip().startswith("<")])


def acp_talk(updates):
    who = {"user_message_chunk": "vos", "agent_message_chunk": "claude"}
    return merge([(who[u["sessionUpdate"]], u.get("content", {}).get("text", "")) for u in updates
                  if u.get("sessionUpdate") in who and isinstance(u.get("content"), dict)])


# --- charla

class RpcBrain:
    """Lo común a Codex y ACP. Misma interfaz que Brain; los callbacks llegan desde otros hilos."""

    def __init__(self, cli, *callbacks):
        self.cli = cli
        self.on_delta, self.on_done, self.on_tool, self.on_permission, self.on_error, self.on_usage = callbacks
        self.lock = threading.RLock()
        self.rpc = self.session = self.queued = None
        self.busy = self.cut = self.ready = self.greeted = self.failed = False
        self.perms, self.gen = {}, 0

    def start(self, cwd, model, resume=None, auto=True, effort=None):
        self.stop()
        with self.lock:
            self.session, self.queued = resume, None
            self.busy = self.cut = self.ready = self.greeted = self.failed = False
            self.perms = {}
            self.cfg = {"cwd": cwd, "model": model, "auto": auto, "effort": effort}
            gen = self.gen
        threading.Thread(target=self._start, args=(gen, resume), daemon=True).start()

    def _start(self, gen, resume):
        def live(fn):
            return lambda *a: fn(*a) if gen == self.gen else None

        try:
            rpc = spawn(self.cli, self.cfg["cwd"], on_notify=live(self._notify), on_request=live(self._request),
                        on_close=live(self._closed))
            with self.lock:
                if gen != self.gen:
                    rpc.stop()
                    return
                self.rpc = rpc
            self._open(rpc, resume)
        except (OSError, RpcError, KeyError) as e:
            if gen == self.gen:
                self.busy, self.failed = False, True
                self.on_error(f"No pude abrir {CLIS[self.cli][0]}: {e}")
                self.on_done(True)
            return
        with self.lock:
            if gen != self.gen:
                return
            self.ready = True
            waiting, self.queued, self.busy = self.queued, None, False
        if waiting:
            self.send(waiting)

    def stop(self):
        with self.lock:
            self.gen += 1
            rpc, self.rpc = self.rpc, None
        if rpc:
            threading.Thread(target=rpc.stop, daemon=True).start()

    def _closed(self, tail):
        if self.ready:
            self.ready, self.busy, self.failed = False, False, True
            self.on_error(f"{CLIS[self.cli][0]} se cerró. {tail}")
            self.on_done(True)

    def send(self, content):
        if self.failed:  # no abrió antes: se intenta de nuevo con este mensaje
            c = self.cfg
            self.start(c["cwd"], c["model"], self.session, c["auto"], c["effort"])
        with self.lock:
            if self.busy or not self.ready:
                self.queued = (self.queued or []) + content
                if self.ready:
                    self.interrupt()
                elif self.rpc is None and not self.busy:
                    self.busy = True  # todavía abriendo
                return
            self.cut, self.busy = False, True
        first = not self.greeted and self.cli != "codex"
        self.greeted = True
        self._prompt(([{"type": "text", "text": f"[Instrucciones de esta llamada]\n{VOICE_PROMPT}\n[Fin]\n"}] if first else []) + content)

    def _cast(self, method, params, callback):
        generation = self.gen

        def current(result, error):
            with self.lock:
                if generation == self.gen:
                    callback(result, error)

        self.rpc.cast(method, params, current)

    def _finish(self, error=None):
        with self.lock:
            was_cut, self.busy = self.cut, False
            nxt, self.queued = self.queued, None
        if error and not was_cut:
            self.on_error(error)
        self.on_done(was_cut)
        if nxt:
            self.send(nxt)

    def interrupt(self):
        with self.lock:
            if self.busy and self.ready and not self.cut:
                self.cut = True
                try:
                    self._cancel()
                except RpcError:
                    pass

    def answer(self, rid, _data, allow):
        body = self.perms.pop(rid, None)
        if body and self.rpc:
            try:
                self.rpc.reply(rid, body[0] if allow else body[1])
            except RpcError:
                pass


class AcpBrain(RpcBrain):
    def _open(self, rpc, resume):
        c = self.cfg
        caps = acp_hello(rpc).get("agentCapabilities", {})
        where = {"cwd": c["cwd"], "mcpServers": []}
        if resume:
            how = "session/resume" if "resume" in caps.get("sessionCapabilities", {}) else "session/load"
            r = rpc.call(how, {"sessionId": resume, **where}, 60)
        else:
            r = rpc.call("session/new", where, 60)
            self.session = r["sessionId"]
        options = r.get("configOptions")
        if c["model"]:
            options = self._set(rpc, options, "model", c["model"])
        if c["effort"]:
            options = self._set(rpc, options, "thought_level", c["effort"])
        # Automático es siempre el modo que aún pregunta lo delicado, nunca el que aprueba todo.
        for category, on, off in (("mode", "auto", "default"), ("permissions", "auto", "off")):
            want = on if c["auto"] else off
            if want in dict(choices(option(options, category))):
                options = self._set(rpc, options, category, want)

    def _set(self, rpc, options, category, value):
        opt = option(options, category)
        if not opt and category == "model":
            raise RpcError(tr("La IA no confirmó el modelo seleccionado."))
        if not opt or opt.get("currentValue") == value:
            return options
        if value not in dict(choices(opt)):
            raise RpcError(f"ya no ofrece «{value}». Elegí otro modelo.")
        return rpc.call("session/set_config_option", {"sessionId": self.session, "configId": opt["id"],
                                                      "value": value}).get("configOptions") or options

    def _prompt(self, content):
        blocks = [{"type": "image", "mimeType": b["source"]["media_type"], "data": b["source"]["data"]}
                  if b["type"] == "image" else {"type": "text", "text": b["text"]} for b in content]
        self._cast("session/prompt", {"sessionId": self.session, "prompt": blocks}, lambda r, e: self._finish(e))

    def _cancel(self):
        self.rpc.notify("session/cancel", {"sessionId": self.session})

    def _notify(self, method, p):
        u = p.get("update", {})
        if method != "session/update" or p.get("sessionId") != self.session or not self.busy or self.cut:
            return
        kind = u.get("sessionUpdate")
        if kind == "agent_message_chunk" and u.get("content", {}).get("type") == "text":
            self.on_delta(u["content"]["text"])
        elif kind == "tool_call":
            self.on_tool(u.get("kind") or "other", {"description": u.get("title") or ""})

    def _request(self, rid, method, p):
        if method != "session/request_permission":
            self.rpc.refuse(rid)
            return
        ids = {o.get("kind"): o["optionId"] for o in reversed(p.get("options", []))}
        pick = lambda k: {"outcome": {"outcome": "selected", "optionId": ids[k]}} if k in ids \
            else {"outcome": {"outcome": "cancelled"}}
        # Sólo por esta vez: «siempre» no se elige nunca por voz.
        self.perms[rid] = (pick("allow_once"), pick("reject_once"))
        call = p.get("toolCall", {})
        self.on_permission(rid, call.get("kind") or "other", {"description": call.get("title") or "", **{
            k: call[k] for k in ("rawInput", "content", "locations") if call.get(k)}})


class CodexBrain(RpcBrain):
    def _open(self, rpc, resume):
        c = self.cfg
        self.turn, self.items = None, {}
        rpc.call("initialize", {"clientInfo": INFO})
        rpc.notify("initialized")
        base = {"cwd": c["cwd"], "model": c["model"] or None, "sandbox": "workspace-write" if c["auto"] else "read-only",
                "developerInstructions": VOICE_PROMPT,
                "approvalPolicy": "on-request" if c["auto"] else "untrusted",
                "approvalsReviewer": "auto_review" if c["auto"] else "user"}
        for left in range(8, -1, -1):
            try:
                r = rpc.call("thread/resume", {"threadId": resume, "excludeTurns": True, **base}, 60) if resume \
                    else rpc.call("thread/start", base, 60)
                break
            except RpcError as e:
                if "active writer" not in str(e) or not left:
                    raise
                time.sleep(0.5)  # el proceso anterior todavía la está soltando
        self.session = r["thread"]["id"]
        rpc.cast("account/rateLimits/read", {}, lambda r, e: r and self._limits(r.get("rateLimits")))

    def _limits(self, limits):
        used = ((limits or {}).get("primary") or {}).get("usedPercent")
        if used is not None:
            self.on_usage(used / 100)

    def _prompt(self, content):
        items = [{"type": "image", "url": f"data:{b['source']['media_type']};base64,{b['source']['data']}"}
                 if b["type"] == "image" else {"type": "text", "text": b["text"], "text_elements": []} for b in content]
        self.turn = None
        self._cast("turn/start", {"threadId": self.session, "input": items, "effort": self.cfg["effort"] or None},
                      self._started)

    def _started(self, r, error):
        if error:
            self._finish(error)
            return
        self.turn = r["turn"]["id"]
        if self.cut:
            self._cancel()  # cortaste antes de que empezara

    def _cancel(self):
        if self.turn:
            self.rpc.cast("turn/interrupt", {"threadId": self.session, "turnId": self.turn}, lambda r, e: None)

    def _notify(self, method, p):
        if method == "account/rateLimits/updated":
            self._limits(p.get("rateLimits"))
        if p.get("threadId") != self.session:
            return
        if method == "item/agentMessage/delta" and not self.cut:
            self.on_delta(p["delta"])
        elif method == "item/started":
            it = p["item"]
            self.items[it["id"]] = it
            kind = {"commandExecution": "execute", "fileChange": "edit", "mcpToolCall": "other", "webSearch": "search"}.get(it["type"])
            if kind and not self.cut:
                files = ", ".join(c.get("path", "") for c in it.get("changes", []))
                self.on_tool(kind, {"description": it.get("command") or files or it.get("tool") or it.get("query") or ""})
        elif method == "item/completed" and p["item"]["type"] == "agentMessage" and not self.cut:
            self.on_delta("\n")
        elif method == "turn/completed":
            t = p["turn"]
            if self.busy and t["id"] == self.turn:
                err = t.get("error") or {}
                self._finish(err.get("message") if t.get("status") == "failed" else None)

    def _request(self, rid, method, p):
        if method not in ("item/commandExecution/requestApproval", "item/fileChange/requestApproval"):
            self.rpc.refuse(rid)
            return
        self.perms[rid] = ({"decision": "accept"}, {"decision": "decline"})
        item = self.items.get(p.get("itemId"), {})
        self.on_permission(rid, "execute" if "command" in method else "edit", {
            "description": p.get("command") or p.get("reason") or "", **{
                k: v for k, v in (("motivo", p.get("reason")), ("carpeta", p.get("cwd")), ("fuera de", p.get("grantRoot")),
                                  ("red", p.get("networkApprovalContext")), ("cambios", item.get("changes"))) if v}})


def make_brain(cli, *callbacks, root=None):
    if cli == "claude":
        return Brain(*callbacks, root=root)
    return CodexBrain(cli, *callbacks) if cli == "codex" else AcpBrain(cli, *callbacks)


# --- catálogo guardado, para que el selector abra al instante

class Catalog:
    PATH = os.path.join(CACHE, "modelos.json")

    def __init__(self, root=None):
        self.root = root
        if root:
            import hashlib
            key = hashlib.sha256(os.fsencode(root)).hexdigest()[:20]
            self.PATH = os.path.join(CACHE, f"modelos-2-{key}.json")
        self.consults = {}
        try:
            with open(self.PATH, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    def consult(self, cli):
        return self.consults.setdefault(cli, Consult(cli, self.root))

    def fresh(self, cli):
        d = self.data.get(cli)
        return bool(d and d.get("models") and time.time() - d["when"] < 12 * 3600)

    def refresh(self, cli):
        try:
            d = {"when": time.time(), "models": self.consult(cli).models(), "error": ""}
        except (OSError, RpcError, KeyError, ValueError) as e:
            d = {"when": 0, "models": self.data.get(cli, {}).get("models", []), "error": str(e)}
        self.data[cli] = d
        self.save()
        return d

    def efforts(self, cli, model):
        m = next((m for m in self.data.get(cli, {}).get("models", []) if m["id"] == model), None)
        if m and m["efforts"] is None:
            m["efforts"] = self.consult(cli).efforts(model)
            self.save()
        return m["efforts"] if m else []

    def save(self):
        os.makedirs(CACHE, exist_ok=True)
        with open(self.PATH, "w", encoding="utf-8") as f:
            json.dump(self.data, f)

    def close(self):
        for c in self.consults.values():
            c.close()
        self.consults = {}
