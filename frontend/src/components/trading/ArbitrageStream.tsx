'use client';

import { useEffect, useState, useRef } from 'react';
import { AlertTriangle, Zap, Circle } from 'lucide-react';
import { Card } from '@/components/ui/Card';

interface ArbitrageOpp {
  id: string;
  symbol: string;
  buy_exchange: string;
  sell_exchange: string;
  spread_percent: number;
  profit_after_fees: number;
  detected_at: string;
}

const API = process.env.NEXT_PUBLIC_ORCHESTRATOR_URL ?? 'http://localhost:8000';

const HEADERS = {
  'Content-Type': 'application/json',
  'X-User-ID': 'demo-user',
  'X-Subscription-Tier': 'starter',
};

export function ArbitrageStream() {
  const [opportunities, setOpportunities] = useState<ArbitrageOpp[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [flashingId, setFlashingId] = useState<string | null>(null);
  const reconnectTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  const readerRef = useRef<ReadableStreamDefaultReader<Uint8Array> | null>(null);

  const connectStream = () => {
    const connect = async () => {
      try {
        setError(null);
        const res = await fetch(`${API}/api/v1/trading/arbitrage/active`, {
          headers: HEADERS,
        });

        if (!res.ok) {
          throw new Error(`Failed to connect: ${res.statusText}`);
        }

        const reader = res.body?.getReader();
        if (!reader) {
          throw new Error('No reader available');
        }

        readerRef.current = reader;
        setConnected(true);
        setLoading(false);

        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split('\n');

          for (let i = 0; i < lines.length - 1; i++) {
            const line = lines[i].trim();
            if (!line) continue;

            // Handle SSE format (data: {...})
            if (line.startsWith('data:')) {
              const jsonStr = line.slice(5).trim();
              try {
                const opp: ArbitrageOpp = JSON.parse(jsonStr);
                setOpportunities((prev) => {
                  const updated = [opp, ...prev].slice(0, 10);
                  return updated;
                });

                // Flash the new opportunity
                setFlashingId(opp.id);
                setTimeout(() => setFlashingId(null), 3000);
              } catch (e) {
                // Ignore JSON parse errors
              }
            }
          }

          buffer = lines[lines.length - 1];
        }
      } catch (e) {
        setConnected(false);
        setError(
          e instanceof Error ? e.message : 'Connection lost'
        );
        if (reconnectTimeoutRef.current) {
          clearTimeout(reconnectTimeoutRef.current);
        }
        reconnectTimeoutRef.current = setTimeout(connect, 3000);
      }
    };

    connect();
  };

  useEffect(() => {
    connectStream();

    return () => {
      if (readerRef.current) {
        readerRef.current.cancel();
      }
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
      }
    };
  }, []);

  const timeAgo = (timestamp: string) => {
    const now = new Date().getTime();
    const then = new Date(timestamp).getTime();
    const diff = Math.floor((now - then) / 1000);

    if (diff < 60) return `${diff}s ago`;
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
    return `${Math.floor(diff / 3600)}h ago`;
  };

  return (
    <Card className="p-6">
      <div className="flex items-center gap-2 mb-5">
        <Zap className="w-4 h-4 text-yellow-400" />
        <h2 className="font-semibold text-white text-sm uppercase tracking-wide">
          Arbitrage Stream
        </h2>
        <div className="flex items-center gap-1.5 ml-auto">
          <Circle
            className={`w-2 h-2 fill-current ${
              connected ? 'text-green-400 animate-pulse' : 'text-gray-600'
            }`}
          />
          <span className="text-xs text-gray-600">
            {connected ? 'Live' : 'Reconnecting...'}
          </span>
        </div>
      </div>

      {error && !connected && (
        <div className="mb-4 flex items-center gap-2 text-red-400 text-sm bg-red-950/30 px-3 py-2 rounded-lg">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          {error}
        </div>
      )}

      {loading && !connected && (
        <div className="py-16 text-center">
          <Zap className="w-10 h-10 mx-auto mb-3 text-gray-700 animate-pulse" />
          <p className="text-sm text-gray-600">Connecting to stream...</p>
        </div>
      )}

      {opportunities.length === 0 && connected && (
        <div className="py-16 text-center">
          <Zap className="w-10 h-10 mx-auto mb-3 text-gray-700" />
          <p className="text-sm text-gray-600">Waiting for arbitrage opportunities...</p>
        </div>
      )}

      {opportunities.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-gray-800">
                <th className="text-left py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide">
                  Symbol
                </th>
                <th className="text-left py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide">
                  Buy
                </th>
                <th className="text-left py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide">
                  Sell
                </th>
                <th className="text-right py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide">
                  Spread
                </th>
                <th className="text-right py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide">
                  Profit
                </th>
                <th className="text-right py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wide">
                  Time
                </th>
              </tr>
            </thead>
            <tbody>
              {opportunities.map((opp) => (
                <tr
                  key={opp.id}
                  className={`border-b border-gray-800/50 transition-colors ${
                    flashingId === opp.id
                      ? 'bg-green-950/40'
                      : 'hover:bg-gray-800/30'
                  }`}
                >
                  <td className="py-3 px-4 font-mono text-white font-medium">
                    {opp.symbol}
                  </td>
                  <td className="py-3 px-4 text-gray-400">
                    {opp.buy_exchange}
                  </td>
                  <td className="py-3 px-4 text-gray-400">
                    {opp.sell_exchange}
                  </td>
                  <td className="py-3 px-4 text-right text-gray-300">
                    {opp.spread_percent.toFixed(3)}%
                  </td>
                  <td className="py-3 px-4 text-right text-green-400 font-medium">
                    ${opp.profit_after_fees.toFixed(2)}
                  </td>
                  <td className="py-3 px-4 text-right text-gray-500 text-xs">
                    {timeAgo(opp.detected_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
