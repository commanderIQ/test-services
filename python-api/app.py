import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

# ---------- state ----------
active_fault = ""
log_level = "info"
mem_ballast = []
error_stop = threading.Event()
error_thread = None


# ---------- structured logging ----------
def log_json(level: str, msg: str, fields: dict = None):
    if log_level == "off":
        return
    if log_level == "error" and level != "error":
        return
    if log_level == "info" and level == "debug":
        return

    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "level": level,
        "msg": msg,
        "service": "test-python-api",
    }
    if fields:
        entry.update(fields)
    print(json.dumps(entry), flush=True)


# ---------- business data ----------
metrics = [
    {"id": 1, "name": "cpu_usage", "value": 72.5, "unit": "percent"},
    {"id": 2, "name": "memory_free", "value": 1024, "unit": "MB"},
    {"id": 3, "name": "disk_iops", "value": 3400, "unit": "ops/s"},
]


# ---------- fault helpers ----------
def maybe_crash():
    """Simulates a real bug: KeyError from missing dict key — the 'bug' the AI agent should find."""
    if active_fault != "crash":
        return
    log_json("error", "unexpected KeyError in metrics processing pipeline", {
        "component": "metrics_handler",
        "hint": "metric_cache was not populated before access",
    })
    # Real bug: accessing a key that doesn't exist in the dict
    cache = {}
    _ = cache["missing_key"]


def allocate_until_oom():
    """Grows memory in 10MB chunks until the pod is OOMKilled."""
    i = 0
    while active_fault == "oom":
        chunk = bytearray(10 * 1024 * 1024)  # 10 MB
        mem_ballast.append(chunk)
        i += 1
        log_json("error", "memory pressure increasing", {
            "allocated_mb": i * 10,
            "component": "memory_manager",
        })
        time.sleep(0.2)


def emit_errors():
    """Logs errors every 500ms until stopped."""
    while not error_stop.is_set():
        log_json("error", "connection refused to downstream analytics-service", {
            "component": "metrics_handler",
            "downstream": "analytics-service:443",
            "retry": 3,
        })
        error_stop.wait(0.5)


def clear_fault():
    global error_thread
    error_stop.set()
    if error_thread and error_thread.is_alive():
        error_thread.join(timeout=2)
    error_thread = None
    mem_ballast.clear()


# ---------- HTTP handler ----------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # suppress default access logs

    def _send_json(self, code: int, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        return json.loads(self.rfile.read(length))

    def do_GET(self):
        path = urlparse(self.path).path

        if path in ("/healthz", "/readyz"):
            if active_fault == "probe":
                log_json("error", "health check failing — probe fault active")
                self._send_json(503, {"status": "unhealthy", "reason": "probe_fault_active"})
            else:
                self._send_json(200, {"status": "ok"})

        elif path == "/api/metrics":
            maybe_crash()
            log_json("info", "listing metrics", {"count": len(metrics)})
            self._send_json(200, metrics)

        elif path == "/status":
            import resource
            mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // (1024 * 1024)
            self._send_json(200, {
                "active_fault": active_fault,
                "log_level": log_level,
                "alloc_mb": mem_mb,
                "threads": threading.active_count(),
            })

        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        global active_fault, log_level, error_thread

        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        if path == "/api/metrics":
            maybe_crash()
            body = self._read_body()
            body["id"] = len(metrics) + 1
            metrics.append(body)
            log_json("info", "metric created", {"metric": body})
            self._send_json(201, body)

        elif path == "/fault/inject":
            fault_type = params.get("type", [""])[0]
            clear_fault()
            error_stop.clear()

            if fault_type == "crash":
                active_fault = "crash"
                log_json("warn", "fault injected: crash — next business request will raise", {})

            elif fault_type == "oom":
                active_fault = "oom"
                log_json("warn", "fault injected: oom — allocating memory until killed", {})
                threading.Thread(target=allocate_until_oom, daemon=True).start()

            elif fault_type == "probe":
                active_fault = "probe"
                log_json("warn", "fault injected: probe — health endpoints will return 503", {})

            elif fault_type == "error":
                active_fault = "error"
                log_json("warn", "fault injected: error — continuous error logging started", {})
                error_thread = threading.Thread(target=emit_errors, daemon=True)
                error_thread.start()

            else:
                self._send_json(400, {"error": "unknown fault type", "allowed": "crash, oom, probe, error"})
                return

            self._send_json(200, {"fault": fault_type, "status": "active"})

        elif path == "/fault/clear":
            clear_fault()
            error_stop.clear()
            active_fault = ""
            log_json("info", "all faults cleared")
            self._send_json(200, {"status": "cleared"})

        elif path == "/logging":
            level = params.get("level", [""])[0]
            if level not in ("debug", "info", "error", "off"):
                self._send_json(400, {"error": "invalid level", "allowed": "debug, info, error, off"})
                return
            log_level = level
            log_json("info", "log level changed", {"level": level})
            self._send_json(200, {"log_level": level})

        else:
            self._send_json(404, {"error": "not found"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8082"))
    log_json("info", "server starting", {"port": port})
    server = HTTPServer(("0.0.0.0", port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log_json("info", "server shutting down")
        sys.exit(0)
