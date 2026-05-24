'use client';

import { useState, useEffect, useCallback } from 'react';
import { Activity, TrendingUp, Zap, AlertTriangle, RefreshCw } from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import dynamic from 'next/dynamic';
const CandlestickChart = dynamic(
  () => import('@/components/trading/CandlestickChart').then(m => m.CandlestickChart),
  { ssr: false, loading: () => <div className="w-full h-96 bg-gray-900 rounded-xl animate-pulse" /> }
);
import { PortfolioPanel } from '@/components/trading/PortfolioPanel';
import { ArbitrageStream } from '@/components/trading/ArbitrageStream';

const API = process.env.NEXT_PUBLIC_ORCHESTRATOR_URL ?? 'http://localhost:8000';

const HEADERS = {
  'Content-Type': 'application/json',
  'X-User-ID': 'demo-user',
  'X-Subscription-Tier': 'starter',
};

interface MarketData {
  symbol: string;
  price: number;
  change: number;
  changePercent: number;
  volume: number;
  timestamp: number;
}

interface TradingSignal {
  symbol: string;
  signal: string;
  confidence: number;
  risk: string;
  indicators: Record<string, number | string>;
}

interface ArbitrageOpportunity {
  id: string;
  symbol: string;
  buyExchange: string;
  sellExchange: string;
  profitPercent: number;
  expiresAt: string;
}

export default function TradingPage() {
  const [symbol, setSymbol] = useState('BTCUSDT');
  const [market, setMarket] = useState<MarketData | null>(null);
  const [signal, setSignal] = useState<TradingSignal | null>(null);
  const [arbitrage, setArbitrage] = useState<ArbitrageOpportunity[]>([]);
  const [loading, setLoading] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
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

  const fetchArbitrage = async () => {
    setLoading('arbitrage');
    try {
      const res = await fetch(`${API}/api/v1/trading/arbitrage/opportunities`, { headers: HEADERS });
      if (!res.ok) throw new Error(`Orchestrator ${res.status}: ${res.statusText}`);
      const data = await res.json();
      setArbitrage(Array.isArray(data) ? data : (data.opportunities ?? []));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Arbitrage scan failed');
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
    <div className="min-h-screen p-8">
      <div className="max-w-7xl mx-auto">

        {/* Header */}
        <div className="mb-8 flex items-end justify-between">
          <div>
            <h1 className="text-3xl font-bold tracking-tight text-white">Thales</h1>
            <p className="text-gray-500 text-sm mt-1">
              First recorded derivatives trader · Thales of Miletus, c. 624–548 BC
            </p>
          </div>
          <div className="text-right text-xs text-gray-600">
            <p>Orchestrator: <span className="text-gray-400 font-mono">{API}</span></p>
            {lastUpdate && (
              <p>Last update: {lastUpdate.toLocaleTimeString()}</p>
            )}
          </div>
        </div>

        {/* Controls */}
        <Card className="p-5 mb-6">
          <div className="flex flex-wrap gap-3 items-end">
            <div>
              <label className="block text-xs font-medium text-gray-400 mb-1.5 uppercase tracking-wide">
                Symbol
              </label>
              <Input
                value={symbol}
                onChange={(e) => setSymbol(e.target.value.toUpperCase())}
                placeholder="BTCUSDT"
                className="w-36"
              />
            </div>
            <Button
              onClick={fetchSignal}
              disabled={loading !== null}
              variant="primary"
            >
              {loading === 'signal' ? (
                <span className="flex items-center gap-2">
                  <RefreshCw className="w-4 h-4 animate-spin" />
                  Analyzing...
                </span>
              ) : 'Get Signal · 50cr'}
            </Button>
            <Button
              onClick={fetchArbitrage}
              disabled={loading !== null}
              variant="secondary"
            >
              {loading === 'arbitrage' ? (
                <span className="flex items-center gap-2">
                  <RefreshCw className="w-4 h-4 animate-spin" />
                  Scanning...
                </span>
              ) : 'Scan Arbitrage · 20cr'}
            </Button>
            <Button onClick={fetchMarket} disabled={loading !== null} variant="secondary">
              <RefreshCw className="w-4 h-4" />
            </Button>
          </div>
          {error && (
            <div className="mt-3 flex items-center gap-2 text-red-400 text-sm bg-red-950/30 px-3 py-2 rounded-lg">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              {error}
            </div>
          )}
        </Card>

        {/* Top Row: Chart + Portfolio */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-6">
          <div className="lg:col-span-2">
            <Card className="p-6">
              <div className="flex items-center gap-2 mb-5">
                <TrendingUp className="w-4 h-4 text-purple-400" />
                <h2 className="font-semibold text-white text-sm uppercase tracking-wide">
                  {symbol} · 1H Chart
                </h2>
              </div>
              <CandlestickChart symbol={symbol} />
            </Card>
          </div>
          <div>
            <PortfolioPanel />
          </div>
        </div>

        {/* Middle Row: Arbitrage Stream */}
        <div className="mb-6">
          <ArbitrageStream />
        </div>

        {/* Bottom Row: Market Data + ML Signal */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">

          {/* Market Data */}
          <Card className="p-6">
            <div className="flex items-center gap-2 mb-5">
              <Activity className="w-4 h-4 text-blue-400" />
              <h2 className="font-semibold text-white text-sm uppercase tracking-wide">Market Data</h2>
              <span className="text-xs text-gray-600 ml-auto">30s refresh</span>
            </div>
            {market ? (
              <div>
                <div className="flex items-start justify-between mb-6">
                  <div>
                    <p className="text-4xl font-bold text-white tabular-nums">
                      ${market.price.toLocaleString()}
                    </p>
                    <p className="text-sm text-gray-500 mt-1 font-mono">{market.symbol}</p>
                  </div>
                  <div className={`text-right ${market.change >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                    <p className="text-xl font-semibold tabular-nums">
                      {market.change >= 0 ? '+' : ''}{market.change.toFixed(2)}
                    </p>
                    <p className="text-sm tabular-nums">
                      {market.changePercent >= 0 ? '+' : ''}{market.changePercent.toFixed(2)}%
                    </p>
                  </div>
                </div>
                <div className="pt-4 border-t border-gray-800 grid grid-cols-2 gap-4">
                  <div>
                    <p className="text-xs text-gray-500 uppercase tracking-wide mb-1">Volume</p>
                    <p className="text-white font-medium tabular-nums">{market.volume.toLocaleString()}</p>
                  </div>
                  <div>
                    <p className="text-xs text-gray-500 uppercase tracking-wide mb-1">Updated</p>
                    <p className="text-white font-medium">
                      {new Date(market.timestamp * 1000).toLocaleTimeString()}
                    </p>
                  </div>
                </div>
              </div>
            ) : (
              <div className="py-16 text-center">
                <Activity className="w-10 h-10 mx-auto mb-3 text-gray-700" />
                <p className="text-sm text-gray-600">Connecting to orchestrator...</p>
              </div>
            )}
          </Card>

          {/* ML Signal */}
          <Card className="p-6">
            <div className="flex items-center gap-2 mb-5">
              <TrendingUp className="w-4 h-4 text-purple-400" />
              <h2 className="font-semibold text-white text-sm uppercase tracking-wide">ML Signal</h2>
              <span className="text-xs text-gray-600 ml-auto">LSTM + XGBoost</span>
            </div>
            {signal ? (
              <div>
                <div className="flex items-center justify-between mb-5">
                  <span className={`text-2xl font-bold px-5 py-2.5 rounded-lg ${
                    signal.signal === 'BUY'  ? 'bg-green-950 text-green-300 border border-green-800' :
                    signal.signal === 'SELL' ? 'bg-red-950 text-red-300 border border-red-800' :
                                               'bg-gray-800 text-gray-300 border border-gray-700'
                  }`}>
                    {signal.signal}
                  </span>
                  <div className="text-right">
                    <p className="text-3xl font-bold text-white tabular-nums">
                      {(signal.confidence * 100).toFixed(1)}%
                    </p>
                    <p className="text-xs text-gray-500 mt-0.5">confidence</p>
                  </div>
                </div>
                <span className={`inline-block text-xs px-3 py-1 rounded-full font-medium mb-5 ${
                  signal.risk === 'LOW'    ? 'bg-green-950 text-green-400 border border-green-800' :
                  signal.risk === 'MEDIUM' ? 'bg-yellow-950 text-yellow-400 border border-yellow-800' :
                                             'bg-red-950 text-red-400 border border-red-800'
                }`}>
                  Risk: {signal.risk}
                </span>
                {Object.keys(signal.indicators).length > 0 && (
                  <div className="pt-4 border-t border-gray-800 space-y-2">
                    {Object.entries(signal.indicators).slice(0, 8).map(([k, v]) => (
                      <div key={k} className="flex justify-between text-sm">
                        <span className="text-gray-500">{k}</span>
                        <span className="text-gray-200 font-mono">
                          {typeof v === 'number' ? v.toFixed(4) : String(v)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <div className="py-16 text-center">
                <TrendingUp className="w-10 h-10 mx-auto mb-3 text-gray-700" />
                <p className="text-sm text-gray-600">Click "Get Signal" to run ML analysis</p>
                <p className="text-xs text-gray-700 mt-1">Costs 50 credits</p>
              </div>
            )}
          </Card>
        </div>

      </div>
    </div>
  );
}
