'use client';

import { useState, useEffect, useCallback } from 'react';
import { Activity, RefreshCw, TrendingUp } from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';

const API = process.env.NEXT_PUBLIC_ORCHESTRATOR_URL ?? 'http://localhost:8000';
const HEADERS = { 'Content-Type': 'application/json', 'X-User-ID': 'demo-user', 'X-Subscription-Tier': 'starter' };

interface Signal {
  symbol: string;
  signal: string;
  confidence: number;
  risk: string;
  indicators: Record<string, number | string>;
  timestamp?: string;
}

interface HistoryItem {
  id: string;
  symbol: string;
  signal_type: string;
  confidence: number;
  created_at: string;
}

const SIGNAL_COLOR: Record<string, string> = {
  BUY:  'bg-trade-up/10 text-trade-up border border-trade-up/20',
  SELL: 'bg-trade-down/10 text-trade-down border border-trade-down/20',
  HOLD: 'bg-muted text-muted-foreground border border-border',
};

const RISK_COLOR: Record<string, string> = {
  LOW:    'text-trade-up',
  MEDIUM: 'text-amber-500',
  HIGH:   'text-trade-down',
};

export default function SignalsPage() {
  const [symbol, setSymbol] = useState('BTCUSDT');
  const [signal, setSignal] = useState<Signal | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [loading, setLoading] = useState(false);

  const fetchHistory = useCallback(async () => {
    try {
      const res = await fetch(`${API}/api/v1/trading/signals/history`, { headers: HEADERS });
      if (res.ok) {
        const data = await res.json();
        setHistory(Array.isArray(data) ? data : (data.signals ?? []));
      }
    } catch {}
  }, []);

  useEffect(() => { fetchHistory(); }, [fetchHistory]);

  const fetchSignal = async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API}/api/v1/trading/signals/${symbol}`, { headers: HEADERS });
      if (res.ok) {
        setSignal(await res.json());
        fetchHistory();
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="animate-fade-up">
      <div className="mb-8">
        <h1 className="text-2xl font-bold tracking-tight text-foreground">ML Signals</h1>
        <p className="text-sm text-muted-foreground mt-1">LSTM + XGBoost ensemble · costs 50 credits per call</p>
      </div>

      {/* Signal generator */}
      <Card className="p-6 mb-6">
        <div className="flex items-center gap-2 mb-5">
          <TrendingUp className="h-4 w-4 text-brand-green" />
          <h2 className="text-sm font-semibold text-foreground uppercase tracking-wide">Generate Signal</h2>
        </div>
        <div className="flex gap-3 items-end">
          <div>
            <label className="block text-xs font-medium text-muted-foreground mb-1.5 uppercase tracking-wide">Symbol</label>
            <Input value={symbol} onChange={e => setSymbol(e.target.value.toUpperCase())} placeholder="BTCUSDT" className="w-36" />
          </div>
          <Button onClick={fetchSignal} disabled={loading}>
            {loading ? <><RefreshCw className="h-4 w-4 mr-2 animate-spin" />Analyzing…</> : 'Run Analysis · 50cr'}
          </Button>
        </div>

        {signal && (
          <div className="mt-6 pt-5 border-t border-border grid grid-cols-1 lg:grid-cols-3 gap-5">
            <div className="flex flex-col gap-3">
              <span className={`inline-flex items-center self-start px-4 py-2 rounded-lg text-lg font-bold ${SIGNAL_COLOR[signal.signal] ?? SIGNAL_COLOR.HOLD}`}>
                {signal.signal}
              </span>
              <div>
                <p className="text-3xl font-bold tabular-nums text-foreground">{(signal.confidence * 100).toFixed(1)}%</p>
                <p className="text-xs text-muted-foreground">confidence</p>
              </div>
              <p className={`text-sm font-medium ${RISK_COLOR[signal.risk] ?? ''}`}>Risk: {signal.risk}</p>
            </div>
            {Object.keys(signal.indicators).length > 0 && (
              <div className="lg:col-span-2 grid grid-cols-2 gap-x-8 gap-y-2">
                {Object.entries(signal.indicators).slice(0, 8).map(([k, v]) => (
                  <div key={k} className="flex justify-between text-sm border-b border-border/50 pb-1.5">
                    <span className="text-muted-foreground">{k}</span>
                    <span className="font-mono font-medium text-foreground">{typeof v === 'number' ? v.toFixed(4) : String(v)}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </Card>

      {/* History */}
      <Card className="p-6">
        <div className="flex items-center gap-2 mb-5">
          <Activity className="h-4 w-4 text-brand-green" />
          <h2 className="text-sm font-semibold text-foreground uppercase tracking-wide">Signal History</h2>
          <Button variant="ghost" size="sm" className="ml-auto" onClick={fetchHistory}>
            <RefreshCw className="h-3.5 w-3.5" />
          </Button>
        </div>
        {history.length === 0 ? (
          <div className="py-16 text-center">
            <Activity className="h-10 w-10 mx-auto mb-3 text-muted-foreground/30" />
            <p className="text-sm text-muted-foreground">No signals generated yet</p>
          </div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border">
                {['Symbol', 'Signal', 'Confidence', 'Date'].map(h => (
                  <th key={h} className="py-3 px-4 text-xs font-semibold text-muted-foreground uppercase tracking-wide text-left last:text-right">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {history.map(item => (
                <tr key={item.id} className="border-b border-border/50 hover:bg-muted/40 transition-colors">
                  <td className="py-3 px-4 font-mono font-semibold text-foreground">{item.symbol}</td>
                  <td className="py-3 px-4">
                    <span className={`px-2.5 py-0.5 rounded-full text-xs font-medium ${SIGNAL_COLOR[item.signal_type] ?? SIGNAL_COLOR.HOLD}`}>
                      {item.signal_type}
                    </span>
                  </td>
                  <td className="py-3 px-4 tabular-nums text-foreground">{(item.confidence * 100).toFixed(1)}%</td>
                  <td className="py-3 px-4 text-right text-xs text-muted-foreground">
                    {new Date(item.created_at).toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
