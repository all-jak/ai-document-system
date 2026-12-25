import "server-only";

/** Where the API runs, as seen from this server. */
export const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";
