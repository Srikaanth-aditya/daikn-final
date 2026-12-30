import { useCallback, useEffect, useState } from 'react';
import { api, clearToken, getToken, setToken } from '../api';

/**
 * Session state: the token in sessionStorage, the user record, and the
 * login/logout calls. The token survives a reload; /api/auth/me decides
 * whether it is still valid.
 */
export function useAuth() {
  const [user, setUser] = useState(null);
  // A stored token means "maybe signed in" — /api/auth/me decides from here.
  const [status, setStatus] = useState(() => (getToken() ? 'loading' : 'anonymous'));

  useEffect(() => {
    let cancelled = false;
    const token = getToken();
    if (!token) return undefined;
    api
      .me()
      .then((data) => {
        if (cancelled) return;
        setUser(data.user);
        setStatus('authenticated');
      })
      .catch(() => {
        if (cancelled) return;
        clearToken();
        setStatus('anonymous');
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (username, password) => {
    const data = await api.login(username, password);
    setToken(data.token);
    setUser(data.user);
    setStatus('authenticated');
    return data.user;
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      // A dead backend must not keep the user stuck in the app.
    }
    clearToken();
    setUser(null);
    setStatus('anonymous');
  }, []);

  return { user, status, login, logout, isAdmin: !!user?.is_admin };
}
