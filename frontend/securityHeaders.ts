const policy = {
  "default-src": ["'none'"],
  "script-src": ["'self'"],
  "style-src": ["'self'"],
  // The dialogs of Radix lock the scroll with a <style> of their own. Attributes stay blocked.
  "style-src-elem": ["'self'", "'unsafe-inline'"],
  "font-src": ["'self'"],
  "img-src": ["'self'", "data:"],
  "connect-src": ["'self'"],
  "worker-src": ["'self'"],
  "base-uri": ["'none'"],
  "form-action": ["'none'"],
  "frame-ancestors": ["'none'"],
};

/** What the server of the frontend has to answer with every file (ADR-040). */
export const securityHeaders = {
  "Content-Security-Policy": Object.entries(policy)
    .map(([directive, sources]) => [directive, ...sources].join(" "))
    .join("; "),
  "Cross-Origin-Opener-Policy": "same-origin",
  "Permissions-Policy": "camera=(), geolocation=(), microphone=()",
  // Addresses carry the IDs of cases and runs.
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
};
