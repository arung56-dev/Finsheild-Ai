import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiRequest, getStoredToken, setStoredToken } from "../services/api";
import type { User } from "../types";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  sessionExpired: boolean;
  login: (username: string, password: string) => Promise<void>;
  demoLogin: (role: "admin" | "analyst" | "investigator") => Promise<void>;
  logout: () => Promise<void>;
  clearSessionExpired: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [sessionExpired, setSessionExpired] = useState<boolean>(false);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setLoading(false);
    } else {
      apiRequest<User>("/api/auth/me")
        .then((u) => setUser(u))
        .catch(() => {
          setStoredToken(null);
          setUser(null);
        })
        .finally(() => setLoading(false));
    }

    const handleUnauthorized = () => {
      setStoredToken(null);
      setUser(null);
      setSessionExpired(true);
    };
    window.addEventListener("finshield:unauthorized", handleUnauthorized);
    return () => window.removeEventListener("finshield:unauthorized", handleUnauthorized);
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const res = await apiRequest<{ access_token: string; user: User }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    setStoredToken(res.access_token);
    setSessionExpired(false);
    setUser(res.user);
  }, []);

  const demoLogin = useCallback(async (role: "admin" | "analyst" | "investigator") => {
    const res = await apiRequest<{ access_token: string; user: User }>(
      `/api/auth/demo-login?role=${encodeURIComponent(role)}`,
      { method: "POST" }
    );
    setStoredToken(res.access_token);
    setSessionExpired(false);
    setUser(res.user);
  }, []);

  const logout = useCallback(async () => {
    try {
      await apiRequest("/api/auth/logout", { method: "POST" });
    } catch {
      // ignore if token already expired
    }
    setStoredToken(null);
    setSessionExpired(false);
    setUser(null);
  }, []);

  const clearSessionExpired = useCallback(() => setSessionExpired(false), []);

  return (
    <AuthContext.Provider
      value={{ user, loading, sessionExpired, login, demoLogin, logout, clearSessionExpired }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return ctx;
}
