/**
 * Single source of truth for the backend base URL.
 * Override with the VITE_API_URL env var in .env; falls back to the dev default.
 */
export const API_URL: string = import.meta.env.VITE_API_URL || 'http://localhost:5000';

/** Base URL with the `/api` path segment already included. */
export const API_BASE: string = `${API_URL}/api`;
