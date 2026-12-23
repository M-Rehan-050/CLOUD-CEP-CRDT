import {
  readdirSync,
  readFileSync,
  writeFileSync,
} from "node:fs";

import {
  join,
  relative,
} from "node:path";

import {
  createHash,
} from "node:crypto";

const DIST = "dist";

// =========================================
// FIND ALL PRODUCTION BUILD FILES
// =========================================

function collectFiles(directory) {
  const result = [];

  for (
    const entry of readdirSync(
      directory,
      { withFileTypes: true }
    )
  ) {
    const fullPath = join(
      directory,
      entry.name
    );

    if (entry.isDirectory()) {
      result.push(
        ...collectFiles(fullPath)
      );
    } else {
      result.push(fullPath);
    }
  }

  return result;
}

const files = collectFiles(DIST)
  .filter(
    (file) =>
      relative(DIST, file) !== "sw.js"
  )
  .sort();

// =========================================
// GENERATE UNIQUE CACHE VERSION
// =========================================

const hash = createHash("sha256");

hash.update(readFileSync(new URL(import.meta.url)));

for (const file of files) {
  hash.update(
    relative(DIST, file)
  );

  hash.update(
    readFileSync(file)
  );
}

const version = hash
  .digest("hex")
  .slice(0, 12);

const assets = files.map(
  (file) =>
    "/" +
    relative(DIST, file)
      .replaceAll("\\", "/")
);

// =========================================
// GENERATE SERVICE WORKER
// =========================================

const worker = `
const CACHE_NAME = "syncwrite-${version}";

const ASSETS = ${JSON.stringify(assets)};

const CACHE_PREFIX = "syncwrite-";

// Install and cache the application.

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(
        CACHE_NAME
      );

      const requests = ASSETS.map(
        (path) =>
          new Request(
            new URL(path, self.location.origin),
            { cache: "reload" }
          )
      );

      await cache.addAll(requests);
    })()
  );
});

// Remove old application cache versions.

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const names = await caches.keys();

      await Promise.all(
        names
          .filter(
            (name) =>
              name.startsWith(CACHE_PREFIX) &&
              name !== CACHE_NAME
          )
          .map(
            (name) => caches.delete(name)
          )
      );

      await self.clients.claim();
    })()
  );
});

// Serve cached application files offline.

self.addEventListener("fetch", (event) => {
  const request = event.request;

  if (request.method !== "GET") {
    return;
  }

  const url = new URL(request.url);

  if (url.origin !== self.location.origin) {
    return;
  }

  // Never cache distributed backend API requests.

  if (
    url.pathname === "/api" ||
    url.pathname.startsWith("/api/")
  ) {
    return;
  }

  // Load the cached application shell.

  if (
    request.mode === "navigate" &&
    url.pathname !== "/sw.js" &&
    (
      url.pathname === "/" ||
      url.pathname === "/index.html" ||
      !ASSETS.includes(url.pathname)
    )
  ) {
    event.respondWith(
      (async () => {
        const cache = await caches.open(
          CACHE_NAME
        );

        const cached = await cache.match(
          "/index.html"
        );

        return cached || fetch(request);
      })()
    );

    return;
  }

  // Load cached JavaScript, CSS and other
  // application assets.

  if (ASSETS.includes(url.pathname)) {
    event.respondWith(
      (async () => {
        const cache = await caches.open(
          CACHE_NAME
        );

        const cached = await cache.match(
          url.pathname
        );

        return cached || fetch(request);
      })()
    );
  }
});
`;

writeFileSync(
  join(DIST, "sw.js"),
  worker.trim(),
  "utf8"
);

console.log(
  "SyncWrite service worker generated"
);

console.log(
  "Cache version:",
  version
);

console.log(
  "Cached assets:",
  assets.length
);
