
const isLocal = window.location.hostname === "localhost" ||
                window.location.hostname === "127.0.0.1";

export const F_url = isLocal
  ? "http://localhost:5174"
  : "https://your-frontend-domain.vercel.app";

export const B_url = isLocal
  ? "http://localhost:8000"
  : "https://ai-agents-inky-mu.vercel.app";

