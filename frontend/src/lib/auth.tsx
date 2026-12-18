import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, ApiError, onAuthProblem, setCsrf } from "./api";

export type Me = {
  id: number;
  email: string;
  full_name: string;
  role: string;
  role_label: string;
  permissions: string[];
  mfa_enabled: boolean;
  mfa_pending: boolean;
  must_change_password: boolean;
  mfa_setup_required: boolean;
  csrf_token: string;
  last_login_at: string | null;
  company_name: string | null;
};

type AuthState = {
  me: Me | null;
  loading: boolean;
  setMe: (me: Me | null) => void;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
  can: (permission: string) => boolean;
};

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMeState] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const queryClient = useQueryClient();

  const setMe = useCallback((value: Me | null) => {
    if (value) setCsrf(value.csrf_token);
    setMeState(value);
  }, []);

  const refresh = useCallback(async () => {
    try {
      setMe(await api.get<Me>("/auth/me"));
    } catch {
      setMe(null);
    } finally {
      setLoading(false);
    }
  }, [setMe]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(
    () =>
      onAuthProblem((error: ApiError) => {
        if (error.status === 401) {
          setMeState(null);
          queryClient.clear();
        } else if (error.code) {
          refresh(); // MFA / password-change state changed: re-read it
        }
      }),
    [queryClient, refresh],
  );

  const logout = useCallback(async () => {
    try {
      await api.post("/auth/logout");
    } finally {
      setMeState(null);
      queryClient.clear();
    }
  }, [queryClient]);

  const can = useCallback((permission: string) => !!me?.permissions.includes(permission), [me]);

  return <AuthContext.Provider value={{ me, loading, setMe, refresh, logout, can }}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth outside AuthProvider");
  return value;
}
