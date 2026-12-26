"""JSON-RPC por entrada/salida estándar, una línea por mensaje: así hablan ACP y Codex."""
import json
import os
import subprocess
import threading

from .system import QUIET, TEXT


class RpcError(Exception):
    pass


def child_env():
    """Sin los ganchos de Orca ni claves que cobren por fuera de la suscripción de Codex o Claude."""
    return {k: v for k, v in os.environ.items()
            if not k.startswith(("CLAUDE", "ANTHROPIC", "ORCA_")) and k != "OPENAI_API_KEY"}


class Rpc:
    """on_notify(método, params), on_request(id, método, params) y on_close(último error) llegan desde el hilo lector."""

    def __init__(self, cmd, cwd, on_notify=None, on_request=None, on_close=None, env=None):
        self.on_notify = on_notify or (lambda m, p: None)
        self.on_request = on_request or (lambda i, m, p: self.refuse(i))
        self.on_close = on_close or (lambda tail: None)
        self.lock, self.n, self.waiting, self.tail, self.closed = threading.Lock(), 0, {}, "", False
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     cwd=cwd, env={**child_env(), **(env or {})}, **TEXT, **QUIET)
        threading.Thread(target=self._errors, daemon=True).start()
        threading.Thread(target=self._read, daemon=True).start()

    def _write(self, obj):
        with self.lock:
            try:
                self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", **obj}) + "\n")
                self.proc.stdin.flush()
            except (OSError, ValueError) as e:
                raise RpcError("El programa se cerró.") from e

    def cast(self, method, params, done):
        """Pide sin esperar: done(resultado, error) llega desde el hilo lector."""
        with self.lock:
            self.n += 1
            n = self.n
            self.waiting[n] = done
        try:
            self._write({"id": n, "method": method, "params": params})
        except RpcError as e:
            if self.waiting.pop(n, None):
                done(None, str(e))

    def call(self, method, params, timeout=40):
        """Pide y espera. Nunca desde el hilo lector."""
        ready, box = threading.Event(), []
        self.cast(method, params, lambda r, e: (box.extend((r, e)), ready.set()))
        if not ready.wait(timeout):
            raise RpcError("No contestó a tiempo.")
        if box[1]:
            raise RpcError(box[1])
        return box[0] or {}

    def notify(self, method, params=None):
        self._write({"method": method, **({"params": params} if params is not None else {})})

    def reply(self, rid, result):
        self._write({"id": rid, "result": result})

    def refuse(self, rid):
        self._write({"id": rid, "error": {"code": -32601, "message": "No disponible en OrbWisp"}})

    def _errors(self):
        for line in self.proc.stderr:
            self.tail = line.strip()[:300] or self.tail

    def _read(self):
        for line in self.proc.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            try:
                if "method" in d and "id" in d:
                    self.on_request(d["id"], d["method"], d.get("params") or {})
                elif "method" in d:
                    self.on_notify(d["method"], d.get("params") or {})
                elif d.get("id") in self.waiting:
                    err = d.get("error")
                    self.waiting.pop(d["id"])(d.get("result"), (err.get("message") or str(err)) if err else None)
            except RpcError:
                break
        self.closed = True
        for done in [self.waiting.pop(k) for k in list(self.waiting)]:
            done(None, self.tail or "El programa se cerró.")
        self.on_close(self.tail)

    def stop(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(1.5)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            self.proc.terminate()
