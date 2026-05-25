'use client';

import { useSession } from 'next-auth/react';

export function useApiHeaders(): Record<string, string> {
  const { data: session } = useSession();

  if (session?.accessToken) {
    return {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${session.accessToken}`,
    };
  }

  // Unauthenticated: Kong anonymous consumer applies demo identity
  return { 'Content-Type': 'application/json' };
}
