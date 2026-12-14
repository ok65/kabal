"""Local JSON bridge. Only the Tk thread runs editor commands."""
import hmac
import json
import os
import queue
import secrets
import socket
import socketserver
import threading
from concurrent.futures import Future, TimeoutError
from pathlib import Path

DIRECTORY = Path.home() / ".kabal" / "sessions"
HOST = "127.0.0.1"
LIMIT = 8 * 1024 * 1024


def _read(stream):
    line = stream.readline(LIMIT + 1)
    if not line.endswith(b"\n") or len(line) > LIMIT:
        raise ValueError("Incomplete message or message larger than 8 MiB.")
    data = json.loads(line.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object.")
    return data


def _send(sock, data):
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8") + b"\n"
    if len(raw) > LIMIT:
        raise ValueError("Message larger than 8 MiB.")
    sock.sendall(raw)


def request(pid, payload):
    path = DIRECTORY / f"{int(pid)}.json"
    try:
        config = json.loads(path.read_text(encoding="ascii"))
        port = config["port"]
        key = bytes.fromhex(config["key"])
        if type(port) is not int or not 1 <= port <= 65535 or len(key) != 32:
            raise ValueError("Invalid Kabal session.")
    except (KeyError, TypeError, FileNotFoundError) as error:
        raise ValueError(f"No valid Kabal session for PID {pid}.") from error
    with socket.create_connection((HOST, port), timeout=1) as sock, sock.makefile("rb") as stream:
        # Authenticate the session before sending drawing data to a potentially reused port.
        nonce = secrets.token_hex(24)
        _send(sock, {"nonce": nonce})
        proof = hmac.digest(key, nonce.encode(), "sha256").hex()
        if not hmac.compare_digest(str(_read(stream).get("proof")).encode(), proof.encode()):
            raise ValueError("Invalid Kabal session.")
        sock.settimeout(12)
        _send(sock, {"key": config["key"], "payload": payload})
        return _read(stream)


def discover():
    sessions = []
    for path in DIRECTORY.glob("*.json"):
        try:
            pid = int(path.stem)
            if request(pid, {"command": "ping"}).get("pid") == pid:
                sessions.append(pid)
        except (OSError, ValueError, RecursionError):
            continue
    return sorted(sessions)


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(2)
        try:
            nonce = _read(self.rfile)["nonce"].encode()
            key = self.server.key
            _send(self.connection, {"proof": hmac.digest(key, nonce, "sha256").hex()})
            packet = _read(self.rfile)
            if not hmac.compare_digest(packet["key"], key.hex()):
                return
            payload = packet["payload"]
            if not isinstance(payload, dict):
                return
            if payload.get("command") == "ping":
                result = {"ok": True, "pid": os.getpid()}
            else:
                future = Future()
                self.server.pending.put((payload, future))
                try:
                    result = future.result(timeout=5)
                except TimeoutError:
                    if not future.cancel():
                        result = future.result()
                    else:
                        result = {"ok": False, "error": "Editor busy. Try again."}
            _send(self.connection, result)
        except (ValueError, KeyError, AttributeError, TypeError, RecursionError):
            _send(self.connection, {"ok": False, "error": "Invalid or oversized message."})
        except OSError:
            pass


class LiveBridge(socketserver.TCPServer):
    def __init__(self, editor):
        DIRECTORY.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = DIRECTORY / f"{os.getpid()}.json"
        self.key = secrets.token_bytes(32)
        self.pending = queue.SimpleQueue()
        self.editor = editor
        super().__init__((HOST, 0), _Handler)
        try:
            self.path.write_text(json.dumps({"port": self.server_address[1], "key": self.key.hex()}),
                                 encoding="ascii")
        except OSError:
            self.server_close()
            raise
        threading.Thread(target=self.serve_forever, args=(0.1,), daemon=True).start()
        self.poll()

    def poll(self):
        if not self.pending.empty():
            payload, future = self.pending.get()
            if future.set_running_or_notify_cancel():
                try:
                    future.set_result({"ok": True, **self.editor.live_command(payload)})
                except Exception as error:
                    future.set_result({"ok": False, "error": str(error)})
        self.editor.after(60, self.poll)

    def close(self):
        self.path.unlink(missing_ok=True)
        self.shutdown()
        self.server_close()
