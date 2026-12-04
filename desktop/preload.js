// Tells the page it runs in the desktop window (window.desktopShell), so it can draw its title-bar
// controls beside the traffic lights, and keeps --zf on <html> set to the page zoom (Cmd +/-), so
// those controls can undo it and stay the size of the traffic lights.
const { contextBridge, webFrame } = require("electron");

contextBridge.exposeInMainWorld("desktopShell", { titleBar: true });

const sync = () => document.documentElement?.style.setProperty("--zf", String(webFrame.getZoomFactor()));
window.addEventListener("DOMContentLoaded", sync);
window.addEventListener("resize", sync); // a zoom change resizes the viewport
