'use client';

import { useEffect, useState } from 'react';
import { useSession } from 'next-auth/react';
import { useApiHeaders } from './useApiHeaders';

interface CurrentUser {
  user_id: string;
  subscription_tier: string;
  credits_balance: number;
  is_authenticated: boolean;
}

const API = process.env.NEXT_PUBLIC_ORCHESTRATOR_URL ?? 'http://localhost:8000';

export function useCurrentUser() {
  const { data: session } = useSession();
  const headers = useApiHeaders();
  const [user, setUser] = useState<CurrentUser | null>(null);

  useEffect(() => {
    fetch(`${API}/api/v1/trading/me`, { headers })
      .then(r => r.ok ? r.json() : null)
      .then(data => data && setUser(data))
      .catch(() => null);
  // Re-fetch when auth state changes
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.accessToken]);

  return user;
}
