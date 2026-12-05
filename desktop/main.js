// Eszett as a Mac app: starts the Python server from the repository folder (app/server.py, the same one
// ./run.sh starts) and shows it in a window. Progress and assistant conversations stay in that folder, shared
// with ./run.sh.
//
// Where the folder and Python are: settings.json beside this file (written by build.sh), which
// ~/Library/Application Support/Eszett/config.json can override ({"practiceDir", "python"}: the key keeps the
// name it had when this folder was the practice repository, so an existing config.json still works).
const { app, BrowserWindow, dialog, nativeTheme, shell } = require("electron");
const { spawn, execFileSync } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const path = require("node:path");

const APP = "language"; // (what the server says it is on /api/status, and the --app it is started with)
const NAME = "Eszett";
// Before anything reads userData: the app's settings, pid file and single-instance lock. setName alone isn't
// enough: Electron fixes userData from package.json's productName at startup.
app.setName(NAME);
// (its data folder keeps the app's earlier name where that one exists: the window's settings and your profile pick are in it)
const legacyData = path.join(app.getPath("appData"), "Language Hub");
app.setPath("userData", fs.existsSync(legacyData) ? legacyData : path.join(app.getPath("appData"), NAME));
app.setAppLogsPath(path.join(app.getPath("home"), "Library", "Logs", NAME));

// A fixed port: the page keeps its settings and chat history per origin, so it must not change between launches.
// ./run.sh uses 8766, so both can run at once.
const PORT = 8778;

const LOG_DIR = path.join(app.getPath("logs"));
let server = null; // the server process this app started (not one it found running)
let adopted = null; // pid of a server an earlier launch started and left behind (a crash): ours to stop
const PID_FILE = () => path.join(app.getPath("userData"), "server.pid");
let win = null;
let quitting = false; // set by Cmd+Q (before-quit): only then does closing the window really close it

function settings() {
  const read = (f) => { try { return JSON.parse(fs.readFileSync(f, "utf8")); } catch { return {}; } };
  return { ...read(path.join(__dirname, "settings.json")), ...read(path.join(app.getPath("userData"), "config.json")) };
}

/** The PATH of a login shell: apps opened from Finder get a bare one, and the server needs `claude`. */
function loginPath() {
  const shellBin = process.env.SHELL || "/bin/zsh";
  try {
    const out = execFileSync(shellBin, ["-ilc", 'printf "__PATH__%s" "$PATH"'], { timeout: 8000, encoding: "utf8" });
    const p = out.split("__PATH__").pop().trim();
    if (p) return p;
  } catch {}
  return [process.env.PATH, "/opt/homebrew/bin", "/usr/local/bin", path.join(process.env.HOME, ".local/bin"), "/usr/bin", "/bin"].filter(Boolean).join(":");
}

/** {app: true} if our server answers on the port, {app: false} if something else holds it, null if free. */
function probe(port) {
  return new Promise((resolve) => {
    const req = http.get({ host: "127.0.0.1", port, path: "/api/status", timeout: 1500 }, (res) => {
      let body = "";
      res.on("data", (c) => (body += c));
      res.on("end", () => { try { const s = JSON.parse(body); resolve({ app: "assistant" in s && s.app === APP }); } catch { resolve({ app: false }); } });
    });
    req.on("timeout", () => { req.destroy(); resolve({ app: false }); });
    req.on("error", () => {
      const s = net.createServer().once("error", () => resolve({ app: false })).once("listening", () => s.close(() => resolve(null)));
      s.listen(port, "127.0.0.1");
    });
  });
}

async function waitReady(port, ms = 30000) {
  const until = Date.now() + ms;
  while (Date.now() < until) {
    if ((await probe(port))?.app) return true;
    if (server && server.exitCode !== null) return false;
    await new Promise((r) => setTimeout(r, 250));
  }
  return false;
}

async function startServer() {
  const { practiceDir, python } = settings();
  if (!practiceDir || !fs.existsSync(path.join(practiceDir, "app", "server.py")))
    throw new Error(`Can't find the Eszett folder (looked in ${practiceDir || "nowhere"}). Set "practiceDir" in ${path.join(app.getPath("userData"), "config.json")}.`);
  const found = await probe(PORT);
  if (found?.app) {
    // Already running: ours if an earlier launch recorded it (then we stop it on quit), else yours.
    let pid = null;
    try { pid = Number(fs.readFileSync(PID_FILE(), "utf8").trim()) || null; } catch {}
    if (pid && isOurServer(pid)) adopted = pid;
    return PORT;
  }
  if (found) throw new Error(`Port ${PORT} is used by another program.`);

  fs.mkdirSync(LOG_DIR, { recursive: true });
  const log = fs.openSync(path.join(LOG_DIR, "server.log"), "a");
  server = spawn(python || "python3", [path.join(practiceDir, "app", "server.py"), "--port", String(PORT), "--no-browser", "--app", APP], {
    cwd: practiceDir, env: { ...process.env, PATH: loginPath(), PYTHONUNBUFFERED: "1" },
    stdio: ["ignore", log, log], detached: true, // its own process group, so quitting stops its children too
  });
  fs.writeFileSync(PID_FILE(), String(server.pid));
  if (!(await waitReady(PORT))) throw new Error(`The server didn't start. See ${path.join(LOG_DIR, "server.log")}.`);
  return PORT;
}

/** Is pid a running server.py on our port (so not a reused pid of something else)? */
function isOurServer(pid) {
  try { return execFileSync("ps", ["-o", "command=", "-p", String(pid)], { encoding: "utf8" }).includes(`server.py --port ${PORT}`); } catch { return false; }
}

function stopServer() {
  const pid = server && server.exitCode === null ? server.pid : adopted;
  if (pid) { try { process.kill(-pid, "SIGTERM"); } catch { try { process.kill(pid, "SIGTERM"); } catch {} } }
  try { fs.rmSync(PID_FILE()); } catch {}
  server = adopted = null;
}

function createWindow(port) {
  const origin = `http://127.0.0.1:${port}`;
  win = new BrowserWindow({
    width: 1440, height: 920, minWidth: 900, minHeight: 600, show: false,
    title: NAME,
    titleBarStyle: "hiddenInset", trafficLightPosition: { x: 16, y: 16 },
    backgroundColor: nativeTheme.shouldUseDarkColors ? "#191919" : "#ffffff",
    webPreferences: { preload: path.join(__dirname, "preload.js"), contextIsolation: true, sandbox: true },
  });
  // Links out of the app open in the browser (web links only); the app's own pages stay in the window. (Compared by
  // origin, not by prefix: "http://127.0.0.1:8778@elsewhere/" starts with the app's address but isn't it.)
  const ours = (url) => { try { return new URL(url).origin === origin; } catch { return false; } };
  const openOut = (url) => { try { if (["http:", "https:", "mailto:"].includes(new URL(url).protocol)) shell.openExternal(url); } catch {} };
  win.webContents.setWindowOpenHandler(({ url }) => { if (!ours(url)) openOut(url); return { action: "deny" }; });
  win.webContents.on("will-navigate", (e, url) => { if (!ours(url)) { e.preventDefault(); openOut(url); } });
  // Only what the app uses: the microphone (speaking practice), the clipboard (copy buttons), and nothing for others.
  const allowed = new Set(["media", "clipboard-sanitized-write"]);
  win.webContents.session.setPermissionRequestHandler((wc, permission, done, details) =>
    done(ours(details.requestingUrl || wc.getURL()) && allowed.has(permission)
      && (permission !== "media" || (details.mediaTypes || []).every((t) => t === "audio"))));  // (the microphone, never the camera)
  win.webContents.session.setPermissionCheckHandler((wc, permission, requestingOrigin) => requestingOrigin === origin && allowed.has(permission));
  win.once("ready-to-show", () => win.show());
  // Full screen hides the traffic lights: the page moves its title-bar buttons into their place.
  const markFullScreen = () => win.webContents.executeJavaScript(`document.documentElement.classList.toggle("fullscreen", ${win.isFullScreen()})`).catch(() => {});
  win.on("enter-full-screen", markFullScreen);
  win.on("leave-full-screen", markFullScreen);
  win.webContents.on("did-finish-load", markFullScreen);
  win.on("closed", () => (win = null));
  // Closing the window hides it, as Mac apps do: the app, its server and the page (and any answer
  // still streaming) keep running; the Dock icon brings it back, Cmd+Q quits.
  win.on("close", (e) => {
    if (quitting) return;
    e.preventDefault();
    if (win.isFullScreen()) { win.once("leave-full-screen", () => win.hide()); win.setFullScreen(false); }
    else win.hide();
  });
  // (with the workspace's key, server.py page_key: the window gets its cookie, which Tandem's routes ask for)
  let key = "";
  try { key = fs.readFileSync(path.join(settings().practiceDir, "notebooks", ".eszett-key"), "utf8").trim(); } catch {}
  win.loadURL(origin + "/" + (key ? `?launch=${encodeURIComponent(key)}` : ""));
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  const reveal = () => { if (!win) return; if (win.isMinimized()) win.restore(); win.show(); win.focus(); };
  app.on("second-instance", reveal);
  app.on("activate", reveal); // the Dock icon, or opening the app again
  app.whenReady().then(async () => {
    try {
      createWindow(await startServer());
    } catch (e) {
      dialog.showErrorBox(`${NAME} couldn't start`, e.message);
      app.quit();
    }
  });
  app.on("window-all-closed", () => {}); // stay running in the Dock, like other Mac apps
  // Quitting (Cmd+Q, the Dock's Quit) stops the server this app started.
  app.on("before-quit", () => { quitting = true; stopServer(); });
  // Killed rather than quit (Activity Monitor, a terminal): still stop the server first.
  for (const sig of ["SIGTERM", "SIGINT", "SIGHUP"]) process.on(sig, () => { stopServer(); app.exit(0); });
}
