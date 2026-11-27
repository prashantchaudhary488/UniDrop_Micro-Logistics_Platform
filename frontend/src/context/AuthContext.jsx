import React, { createContext, useContext, useState, useEffect, useCallback, useRef } from 'react';
import authService from '../services/authService';

const AuthContext = createContext(null);

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(() => localStorage.getItem('unidrop_access_token'));
  const [isLoading, setIsLoading] = useState(true);

  const generation = useRef(0);
  const begin = useCallback(() => {
    const id = ++generation.current;
    const stored = localStorage.getItem('unidrop_access_token');
    return () => id === generation.current && localStorage.getItem('unidrop_access_token') === stored;
  }, []);

  // Load existing profile if token exists in localStorage
  useEffect(() => {
    let isMounted = true;
    const initializeAuth = async () => {
      const current = begin();
      const storedToken = localStorage.getItem('unidrop_access_token');
      if (!storedToken) {
        if (isMounted) setIsLoading(false);
        return;
      }

      try {
        const profile = await authService.getMe();
        if (isMounted && current()) {
          setUser(profile);
          setToken(storedToken);
        }
      } catch {
        console.warn('Session expired or invalid token.');
        if (isMounted && current()) {
          localStorage.removeItem('unidrop_access_token');
          setUser(null);
          setToken(null);
          setIsLoading(false);
        }
      } finally {
        if (isMounted && current()) setIsLoading(false);
      }
    };

    function clearChangedSession(event) {
      if (event.storageArea !== localStorage || (event.key !== 'unidrop_access_token' && event.key !== null)) return;
      // Ignore delayed storage events superseded by a newer local or remote write.
      if (localStorage.getItem('unidrop_access_token') !== event.newValue) return;
      generation.current += 1;
      setToken(null);
      setUser(null);
      setIsLoading(false);
    }

    initializeAuth();
    window.addEventListener('storage', clearChangedSession);
    return () => {
      isMounted = false;
      window.removeEventListener('storage', clearChangedSession);
    };
  }, [begin]);

  const login = useCallback(async (email, password) => {
    const current = begin();
    setIsLoading(true);
    try {
      const data = await authService.login(email, password);
      if (!current()) return { success: false, error: 'The session changed. Please sign in again.' };
      localStorage.setItem('unidrop_access_token', data.access_token);
      setToken(data.access_token);
      setUser(data.user);
      setIsLoading(false);
      return { success: true, user: data.user };
    } catch (err) {
      if (!current()) return { success: false, error: 'The session changed. Please sign in again.' };
      const msg = err.response?.data?.error?.message || err.message || 'Login failed';
      return { success: false, error: msg };
    } finally {
      if (current()) setIsLoading(false);
    }
  }, [begin]);

  const demoLogin = useCallback(async (role) => {
    const current = begin();
    setIsLoading(true);
    try {
      const data = await authService.demoLogin(role);
      if (!current()) return { success: false, error: 'The session changed. Please sign in again.' };
      localStorage.setItem('unidrop_access_token', data.access_token);
      setToken(data.access_token);
      setUser(data.user);
      setIsLoading(false);
      return { success: true, user: data.user };
    } catch (err) {
      if (!current()) return { success: false, error: 'The session changed. Please sign in again.' };
      const msg = err.response?.data?.error?.message || err.message || 'Demo login failed';
      return { success: false, error: msg };
    } finally {
      if (current()) setIsLoading(false);
    }
  }, [begin]);

  const logout = useCallback(async () => {
    const current = begin();
    setIsLoading(true);
    try {
      await authService.logout();
    } finally {
      if (current()) {
        localStorage.removeItem('unidrop_access_token');
        setToken(null);
        setUser(null);
        setIsLoading(false);
      }
    }
  }, [begin]);

  const value = {
    user,
    token,
    role: user?.role || null,
    isAuthenticated: !!token && !!user,
    isLoading,
    login,
    demoLogin,
    logout,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
