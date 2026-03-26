const express = require("express");

const app = express();
app.use(express.json());

// ---------- state ----------
let activeFault = "";
let logLevel = "info";
let memBallast = [];
let errorInterval = null;

// ---------- structured logging ----------
function log(level, msg, fields = {}) {
  if (logLevel === "off") return;
  if (logLevel === "error" && level !== "error") return;
  if (logLevel === "info" && level === "debug") return;

  const entry = {
    ts: new Date().toISOString(),
    level,
    msg,
    service: "test-node-api",
    ...fields,
  };
  console.log(JSON.stringify(entry));
}

// ---------- health probes ----------
app.get("/healthz", (_req, res) => {
  if (activeFault === "probe") {
    log("error", "health check failing — probe fault active");
    return res.status(503).json({ status: "unhealthy", reason: "probe_fault_active" });
  }
  res.json({ status: "ok" });
});
app.get("/readyz", (_req, res) => {
  if (activeFault === "probe") {
    return res.status(503).json({ status: "unhealthy", reason: "probe_fault_active" });
  }
  res.json({ status: "ok" });
});

// ---------- business logic ----------
const items = [
  { id: 1, name: "sensor-alpha", price: 29.99, stock: 150 },
  { id: 2, name: "sensor-beta", price: 49.99, stock: 80 },
  { id: 3, name: "relay-module", price: 12.50, stock: 300 },
];

app.get("/api/items", (_req, res) => {
  maybeCrash();
  log("info", "listing items", { count: items.length });
  res.json(items);
});

app.post("/api/items", (req, res) => {
  maybeCrash();
  const item = { id: items.length + 1, ...req.body, stock: req.body.stock || 0 };
  items.push(item);
  log("info", "item created", { item });
  res.status(201).json(item);
});

// Simulates a real bug: accessing property on undefined — the "bug" the AI agent should find
function maybeCrash() {
  if (activeFault !== "crash") return;
  log("error", "unexpected TypeError in item processing pipeline", {
    component: "item_handler",
    hint: "itemCache was not initialised before use",
  });
  // Simulate real unhandled error — accessing property on undefined
  const cache = undefined;
  cache.get("key");
}

// ---------- fault injection ----------
app.post("/fault/inject", (req, res) => {
  const type = req.query.type;
  clearFault();

  switch (type) {
    case "crash":
      activeFault = "crash";
      log("warn", "fault injected: crash — next business request will throw", {});
      break;

    case "oom":
      activeFault = "oom";
      log("warn", "fault injected: oom — allocating memory until killed", {});
      allocateUntilOOM();
      break;

    case "probe":
      activeFault = "probe";
      log("warn", "fault injected: probe — health endpoints will return 503", {});
      break;

    case "error":
      activeFault = "error";
      log("warn", "fault injected: error — continuous error logging started", {});
      errorInterval = setInterval(() => {
        log("error", "connection timeout to downstream inventory-service", {
          component: "item_handler",
          downstream: "inventory-service:443",
          retry: 3,
        });
      }, 500);
      break;

    default:
      return res.status(400).json({ error: "unknown fault type", allowed: "crash, oom, probe, error" });
  }

  res.json({ fault: type, status: "active" });
});

app.post("/fault/clear", (_req, res) => {
  clearFault();
  activeFault = "";
  log("info", "all faults cleared");
  res.json({ status: "cleared" });
});

function clearFault() {
  if (errorInterval) {
    clearInterval(errorInterval);
    errorInterval = null;
  }
  memBallast = [];
  if (global.gc) global.gc();
}

function allocateUntilOOM() {
  let i = 0;
  const grow = () => {
    if (activeFault !== "oom") return;
    const chunk = Buffer.alloc(10 * 1024 * 1024, i % 256); // 10 MB
    memBallast.push(chunk);
    i++;
    log("error", "memory pressure increasing", {
      allocated_mb: i * 10,
      component: "memory_manager",
    });
    setTimeout(grow, 200);
  };
  grow();
}

// ---------- logging control ----------
app.post("/logging", (req, res) => {
  const level = req.query.level;
  if (!["debug", "info", "error", "off"].includes(level)) {
    return res.status(400).json({ error: "invalid level", allowed: "debug, info, error, off" });
  }
  logLevel = level;
  log("info", "log level changed", { level });
  res.json({ log_level: level });
});

// ---------- status ----------
app.get("/status", (_req, res) => {
  const mem = process.memoryUsage();
  res.json({
    active_fault: activeFault,
    log_level: logLevel,
    alloc_mb: Math.round(mem.heapUsed / 1024 / 1024),
    uptime_s: Math.round(process.uptime()),
  });
});

// ---------- start ----------
const port = process.env.PORT || 8081;
app.listen(port, () => {
  log("info", "server starting", { port });
});
