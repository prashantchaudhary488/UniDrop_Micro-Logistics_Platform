/**
 * Authentication API Service.
 */

import apiClient from './api';
import { AUTH_TIMEOUT_MS } from './authFeedback';

export const authService = {
  /**
   * Standard login with email and password.
   */
  async login(email, password) {
    const response = await apiClient.post('/v1/auth/login', { email, password }, { timeout: AUTH_TIMEOUT_MS });
    return response.data;
  },

  /**
   * One-click demo login for academic evaluation.
   */
  async demoLogin(role) {
    const response = await apiClient.post('/v1/auth/demo-login', { role });
    return response.data;
  },

  /**
   * Retrieve current authenticated user profile.
   */
  async getMe() {
    const response = await apiClient.get('/v1/auth/me', { timeout: AUTH_TIMEOUT_MS });
    return response.data;
  },

  /**
   * Log out session.
   */
  async logout() {
    try {
      await apiClient.post('/v1/auth/logout');
    } catch {
      console.warn('Logout endpoint failed.');
    }
  },

  /**
   * Retrieve database connection status (live vs simulated mock mode).
   */
  async getDbStatus() {
    const response = await apiClient.get('/v1/auth/db-status');
    return response.data;
  },
};

export default authService;
