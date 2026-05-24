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
const HEADERS = { 'Content-Type': 'application/json', 'X-User-ID': 'demo-user', 'X-Subscription-Tier': 'starter' };

export function ArbitrageStream() {
  const [opportunities, setOpportunities] = useState<ArbitrageOpp[]>([]);
  const [loading, setLoading]     = useState(true);
  const [error, setError]         = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [flashingId, setFlashingId] = useState<string | null>(null);
  const reconnectRef = useRef<NodeJS.Timeout | null>(null);
  const readerRef    = useRef<ReadableStreamDefaultReader<Uint8Array> | null>(null);

  const connectStream = () => {
    const connect = async () => {
      try {
        setError(null);
        const res = await fetch(`${API}/api/v1/trading/arbitrage/active`, { headers: HEADERS });
        if (!res.ok) throw new Error(`Failed to connect: ${res.statusText}`);

        const reader = res.body?.getReader();
        if (!reader) throw new Error('No reader available');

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
            if (!line || !line.startsWith('data:')) continue;
            try {
              const opp: ArbitrageOpp = JSON.parse(line.slice(5).trim());
              setOpportunities(prev => [opp, ...prev].slice(0, 10));
              setFlashingId(opp.id);
              setTimeout(() => setFlashingId(null), 3000);
            } catch {}
          }
          buffer = lines[lines.length - 1];
        }
      } catch (e) {
        setConnected(false);
        setError(e instanceof Error ? e.message : 'Connection lost');
        reconnectRef.current = setTimeout(connect, 3000);
      }
    };
    connect();
  };

  useEffect(() => {
    connectStream();
    return () => {
      readerRef.current?.cancel();
      if (reconnectRef.current) clearTimeout(reconnectRef.current);
    };
  }, []);

  const timeAgo = (ts: string) => {
    const diff = Math.floor((Date.now() - new Date(ts).getTime()) / 1000);
    if (diff < 60) return `${diff}s ago`;
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
    return `${Math.floor(diff / 3600)}h ago`;
  };

  return (
    <Card className="p-6">
      <div className="flex items-center gap-2 mb-5">
        <Zap className="h-4 w-4 text-brand-green" />
        <h2 className="text-sm font-semibold text-foreground uppercase tracking-wide">Arbitrage Stream</h2>
        <div className="flex items-center gap-1.5 ml-auto">
          <Circle className={`h-2 w-2 fill-current ${connected ? 'text-trade-up animate-pulse' : 'text-muted-foreground/40'}`} />
          <span className="text-xs text-muted-foreground">{connected ? 'Live' : 'Connecting…'}</span>
        </div>
      </div>

      {error && !connected && (
        <div className="mb-4 flex items-center gap-2 text-destructive text-sm bg-destructive/10 px-3 py-2 rounded-lg">
          <AlertTriangle className="h-4 w-4 shrink-0" />{error}
        </div>
      )}

      {loading && !connected && (
        <div className="py-16 text-center">
          <Zap className="h-10 w-10 mx-auto mb-3 text-muted-foreground/30 animate-pulse" />
          <p className="text-sm text-muted-foreground">Connecting to stream…</p>
        </div>
      )}

      {opportunities.length === 0 && connected && (
        <div className="py-16 text-center">
          <Zap className="h-10 w-10 mx-auto mb-3 text-muted-foreground/30" />
          <p className="text-sm text-muted-foreground">Waiting for arbitrage opportunities…</p>
        </div>
      )}

      {opportunities.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border">
                {['Symbol', 'Buy', 'Sell', 'Spread', 'Profit', 'Time'].map(h => (
                  <th key={h} className="py-3 px-4 text-xs font-semibold text-muted-foreground uppercase tracking-wide text-left last:text-right">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {opportunities.map((opp) => (
                <tr key={opp.id} className={`border-b border-border/50 transition-colors ${flashingId === opp.id ? 'bg-brand-green/5' : 'hover:bg-muted/40'}`}>
                  <td className="py-3 px-4 font-mono font-semibold text-foreground">{opp.symbol}</td>
                  <td className="py-3 px-4 text-muted-foreground">{opp.buy_exchange}</td>
                  <td className="py-3 px-4 text-muted-foreground">{opp.sell_exchange}</td>
                  <td className="py-3 px-4 text-foreground">{opp.spread_percent.toFixed(3)}%</td>
                  <td className="py-3 px-4 text-trade-up font-semibold">${opp.profit_after_fees.toFixed(2)}</td>
                  <td className="py-3 px-4 text-right text-xs text-muted-foreground">{timeAgo(opp.detected_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
