// Minimal service worker so ArtisanProof is installable as a PWA.
// Verification requests always hit the live server.
self.addEventListener("install", (event) => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  // Pass through to network so verification and counters are never served stale.
  return;
});
