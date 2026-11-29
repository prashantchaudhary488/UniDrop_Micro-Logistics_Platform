/**
 * Centralized Axios HTTP Client for UniDrop.
 */

import axios from 'axios';

// Base URL falls back to relative /api when using Vite proxy in local dev
const baseURL = import.meta.env.VITE_API_BASE_URL || '/api';

const apiClient = axios.create({
  baseURL,
  timeout: 10000,
  headers: {
    'Content-Type': 'application/json',
    Accept: 'application/json',
  },
});

// Request interceptor for logging & Supabase JWT bearer injection
apiClient.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('unidrop_access_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

// Response interceptor for consistent error extraction
apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.config?.url?.startsWith('/v1/auth/')) return Promise.reject(error);
    const errorDetail = error.response?.data?.error?.message || error.message || 'Network request failed';
    console.error(`[API Error] ${error.config?.url}:`, errorDetail);
    return Promise.reject(error);
  }
);

/**
 * Health check verification against backend.
 * Checks GET /api/health (or relative /health through proxy).
 */
export const checkBackendHealth = async () => {
  const startTime = performance.now();
  try {
    const response = await apiClient.get('/health');
    const latencyMs = Math.round(performance.now() - startTime);
    return {
      connected: true,
      data: response.data,
      latencyMs,
      error: null,
    };
  } catch (error) {
    const latencyMs = Math.round(performance.now() - startTime);
    return {
      connected: false,
      data: null,
      latencyMs,
      error: error.response?.data?.error?.message || error.message || 'Cannot connect to backend server',
    };
  }
};

export default apiClient;
