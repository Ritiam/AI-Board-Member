// Minimal service worker: it only exists so browsers treat the site as an installable app.
// It does not cache anything, so the page and the login always come live from the server.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", () => {});
