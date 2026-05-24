'use client';

import { useState, useEffect, useCallback } from 'react';
import { Activity, TrendingUp, RefreshCw, AlertTriangle } from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import dynamic from 'next/dynamic';

const CandlestickChart = dynamic(
  () => import('@/components/trading/CandlestickChart').then(m => m.CandlestickChart),
  { ssr: false, loading: () => <div className="w-full h-96 rounded-xl animate-pulse bg-muted" /> }
);

import { PortfolioPanel } from '@/components/trading/PortfolioPanel';
import { ArbitrageStream } from '@/components/trading/ArbitrageStream';

const API = process.env.NEXT_PUBLIC_ORCHESTRATOR_URL ?? 'http://localhost:8000';
const HEADERS = { 'Content-Type': 'application/json', 'X-User-ID': 'demo-user', 'X-Subscription-Tier': 'starter' };

interface MarketData {
  symbol: string;
  price: number;
  volume: number;
  high_24h: number;
  low_24h: number;
  change_24h: number;
  timestamp: string;
}
interface TradingSignal {
  symbol: string;
  signal: string;
  confidence: number;
  risk: string;
  indicators: Record<string, number | string>;
}

const SIGNAL_STYLE: Record<string, string> = {
  BUY:  'bg-trade-up/10 text-trade-up border border-trade-up/20',
  SELL: 'bg-trade-down/10 text-trade-down border border-trade-down/20',
  HOLD: 'bg-muted text-muted-foreground border border-border',
};
const RISK_STYLE: Record<string, string> = {
  LOW:    'bg-trade-up/10 text-trade-up border border-trade-up/20',
  MEDIUM: 'bg-amber-500/10 text-amber-600 border border-amber-500/20',
  HIGH:   'bg-trade-down/10 text-trade-down border border-trade-down/20',
};

export default function TradingPage() {
  const [symbol, setSymbol]       = useState('BTCUSDT');
  const [market, setMarket]       = useState<MarketData | null>(null);
  const [signal, setSignal]       = useState<TradingSignal | null>(null);
  const [loading, setLoading]     = useState<string | null>(null);
  const [error, setError]         = useState<string | null>(null);
  const [lastUpdate, setLastUpdate] = useState<Date | null>(null);

  const fetchMarket = useCallback(async () => {
    try {
      const res = await fetch(`${API}/api/v1/trading/market/${symbol}`, { headers: HEADERS });
      if (!res.ok) throw new Error(`Orchestrator ${res.status}: ${res.statusText}`);
      setMarket(await res.json());
      setLastUpdate(new Date());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to reach orchestrator at ' + API);
    }
  }, [symbol]);

  const fetchSignal = async () => {
    setLoading('signal');
    try {
      const res = await fetch(`${API}/api/v1/trading/signals/${symbol}`, { headers: HEADERS });
      if (!res.ok) throw new Error(`Orchestrator ${res.status}: ${res.statusText}`);
      setSignal(await res.json());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Signal fetch failed');
    } finally {
      setLoading(null);
    }
  };

  useEffect(() => {
    fetchMarket();
    const id = setInterval(fetchMarket, 30_000);
    return () => clearInterval(id);
  }, [fetchMarket]);

  return (
    <div className="animate-fade-up">
      {/* Header */}
      <div className="mb-8 flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">Trading Dashboard</h1>
          <p className="text-sm text-muted-foreground mt-1">
            First recorded derivatives trader · Thales of Miletus, c. 624–548 BC
          </p>
        </div>
        {lastUpdate && <p className="text-xs text-muted-foreground">Updated {lastUpdate.toLocaleTimeString()}</p>}
      </div>

      {/* Controls */}
      <Card className="p-5 mb-6">
        <div className="flex flex-wrap gap-3 items-end">
          <div>
            <label className="block text-xs font-semibold text-muted-foreground mb-1.5 uppercase tracking-wide">Symbol</label>
            <Input value={symbol} onChange={e => setSymbol(e.target.value.toUpperCase())} placeholder="BTCUSDT" className="w-36" />
          </div>
          <Button onClick={fetchSignal} disabled={loading !== null}>
            {loading === 'signal' ? <><RefreshCw className="h-4 w-4 mr-2 animate-spin" />Analyzing…</> : 'Get Signal · 50cr'}
          </Button>
          <Button variant="secondary" onClick={fetchMarket} disabled={loading !== null}>
            <RefreshCw className="h-4 w-4" />
          </Button>
        </div>
        {error && (
          <div className="mt-3 flex items-center gap-2 text-destructive text-sm bg-destructive/10 px-3 py-2 rounded-lg">
            <AlertTriangle className="h-4 w-4 shrink-0" />{error}
          </div>
        )}
      </Card>

      {/* Chart + Portfolio */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-6">
        <div className="lg:col-span-2">
          <Card className="p-6">
            <div className="flex items-center gap-2 mb-5">
              <TrendingUp className="h-4 w-4 text-brand-green" />
              <h2 className="text-sm font-semibold text-foreground uppercase tracking-wide">{symbol} · 1H Chart</h2>
            </div>
            <CandlestickChart symbol={symbol} />
          </Card>
        </div>
        <PortfolioPanel />
      </div>

      {/* Arbitrage stream */}
      <div className="mb-6">
        <ArbitrageStream />
      </div>

      {/* Market data + ML signal */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">

        <Card className="p-6">
          <div className="flex items-center gap-2 mb-5">
            <Activity className="h-4 w-4 text-brand-blue" />
            <h2 className="text-sm font-semibold text-foreground uppercase tracking-wide">Market Data</h2>
            <span className="text-xs text-muted-foreground ml-auto">30s refresh</span>
          </div>
          {market ? (
            <div>
              <div className="flex items-start justify-between mb-6">
                <div>
                  <p className="text-4xl font-bold text-foreground tabular-nums">${market.price.toLocaleString()}</p>
                  <p className="text-sm text-muted-foreground mt-1 font-mono">{market.symbol}</p>
                </div>
                <div className={`text-right ${market.change_24h >= 0 ? 'text-trade-up' : 'text-trade-down'}`}>
                  <p className="text-xl font-semibold tabular-nums">
                    {market.change_24h >= 0 ? '+' : ''}{market.change_24h.toFixed(2)}%
                  </p>
                  <div className="text-xs mt-0.5 space-y-0.5 text-right">
                    <p className="text-muted-foreground">H: {market.high_24h.toLocaleString()}</p>
                    <p className="text-muted-foreground">L: {market.low_24h.toLocaleString()}</p>
                  </div>
                </div>
              </div>
              <div className="pt-4 border-t border-border grid grid-cols-2 gap-4">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground mb-1">Volume</p>
                  <p className="text-foreground font-medium tabular-nums">{market.volume.toLocaleString()}</p>
                </div>
                <div>
                  <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground mb-1">Updated</p>
                  <p className="text-foreground font-medium">{new Date(market.timestamp).toLocaleTimeString()}</p>
                </div>
              </div>
            </div>
          ) : (
            <div className="py-16 text-center">
              <Activity className="h-10 w-10 mx-auto mb-3 text-muted-foreground/30" />
              <p className="text-sm text-muted-foreground">Connecting to orchestrator…</p>
            </div>
          )}
        </Card>

        <Card className="p-6">
          <div className="flex items-center gap-2 mb-5">
            <TrendingUp className="h-4 w-4 text-brand-green" />
            <h2 className="text-sm font-semibold text-foreground uppercase tracking-wide">ML Signal</h2>
            <span className="text-xs text-muted-foreground ml-auto">LSTM + XGBoost</span>
          </div>
          {signal ? (
            <div>
              <div className="flex items-center justify-between mb-5">
                <span className={`text-2xl font-bold px-5 py-2.5 rounded-lg ${SIGNAL_STYLE[signal.signal] ?? SIGNAL_STYLE.HOLD}`}>
                  {signal.signal}
                </span>
                <div className="text-right">
                  <p className="text-3xl font-bold text-foreground tabular-nums">{(signal.confidence * 100).toFixed(1)}%</p>
                  <p className="text-xs text-muted-foreground mt-0.5">confidence</p>
                </div>
              </div>
              <span className={`inline-block text-xs px-3 py-1 rounded-full font-medium mb-5 ${RISK_STYLE[signal.risk] ?? RISK_STYLE.HIGH}`}>
                Risk: {signal.risk}
              </span>
              {Object.keys(signal.indicators).length > 0 && (
                <div className="pt-4 border-t border-border space-y-2">
                  {Object.entries(signal.indicators).slice(0, 8).map(([k, v]) => (
                    <div key={k} className="flex justify-between text-sm">
                      <span className="text-muted-foreground">{k}</span>
                      <span className="font-mono font-medium text-foreground">
                        {typeof v === 'number' ? v.toFixed(4) : String(v)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="py-16 text-center">
              <TrendingUp className="h-10 w-10 mx-auto mb-3 text-muted-foreground/30" />
              <p className="text-sm text-muted-foreground">Click "Get Signal" to run ML analysis</p>
              <p className="text-xs text-muted-foreground/60 mt-1">Costs 50 credits</p>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
