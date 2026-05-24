'use client';

import { useState } from 'react';
import { FlaskConical, RefreshCw, TrendingUp, BarChart2 } from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';

const BACKTEST_API = 'http://localhost:8082';
const HEADERS = { 'Content-Type': 'application/json' };

interface BacktestResult {
  strategy: string;
  symbol: string;
  total_return: number;
  sharpe_ratio: number;
  max_drawdown: number;
  win_rate: number;
  total_trades: number;
  start_date: string;
  end_date: string;
}

const STRATEGIES = ['ma_crossover', 'rsi', 'bollinger'];

export default function BacktestPage() {
  const [symbol, setSymbol]     = useState('BTC-USD');
  const [strategy, setStrategy] = useState('ma_crossover');
  const [startDate, setStart]   = useState('2023-01-01');
  const [endDate, setEnd]       = useState('2024-01-01');
  const [loading, setLoading]   = useState(false);
  const [result, setResult]     = useState<BacktestResult | null>(null);
  const [error, setError]       = useState<string | null>(null);

  const run = async () => {
    setLoading(true);
    setError(null);
    setResult(null);
    try {
      const res = await fetch(`${BACKTEST_API}/backtest`, {
        method: 'POST',
        headers: HEADERS,
        body: JSON.stringify({ symbol, strategy, start_date: startDate, end_date: endDate }),
      });
      if (!res.ok) throw new Error(`Backtest engine ${res.status}`);
      setResult(await res.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Backtest failed');
    } finally {
      setLoading(false);
    }
  };

  const metricColor = (v: number, good: 'high' | 'low') => {
    if (good === 'high') return v > 0 ? 'text-trade-up' : 'text-trade-down';
    return v < -0.1 ? 'text-trade-down' : v < -0.05 ? 'text-amber-500' : 'text-trade-up';
  };

  return (
    <div className="animate-fade-up">
      <div className="mb-8">
        <h1 className="text-2xl font-bold tracking-tight text-foreground">Backtesting</h1>
        <p className="text-sm text-muted-foreground mt-1">Replay strategies on historical data · VectorBT engine</p>
      </div>

      <Card className="p-6 mb-6">
        <div className="flex items-center gap-2 mb-5">
          <FlaskConical className="h-4 w-4 text-brand-green" />
          <h2 className="text-sm font-semibold text-foreground uppercase tracking-wide">Run Backtest</h2>
        </div>

        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-5">
          <div>
            <label className="block text-xs font-medium text-muted-foreground mb-1.5 uppercase tracking-wide">Symbol</label>
            <Input value={symbol} onChange={e => setSymbol(e.target.value.toUpperCase())} placeholder="BTC-USD" />
          </div>
          <div>
            <label className="block text-xs font-medium text-muted-foreground mb-1.5 uppercase tracking-wide">Strategy</label>
            <select
              value={strategy}
              onChange={e => setStrategy(e.target.value)}
              className="w-full rounded-lg border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-green/30 focus:border-brand-green"
            >
              {STRATEGIES.map(s => <option key={s} value={s}>{s.replace('_', ' ').toUpperCase()}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-muted-foreground mb-1.5 uppercase tracking-wide">Start Date</label>
            <Input type="date" value={startDate} onChange={e => setStart(e.target.value)} />
          </div>
          <div>
            <label className="block text-xs font-medium text-muted-foreground mb-1.5 uppercase tracking-wide">End Date</label>
            <Input type="date" value={endDate} onChange={e => setEnd(e.target.value)} />
          </div>
        </div>

        <Button onClick={run} disabled={loading}>
          {loading ? <><RefreshCw className="h-4 w-4 mr-2 animate-spin" />Running…</> : 'Run Backtest'}
        </Button>

        {error && <p className="mt-3 text-sm text-destructive">{error}</p>}
      </Card>

      {result && (
        <Card className="p-6 animate-fade-up">
          <div className="flex items-center gap-2 mb-5">
            <BarChart2 className="h-4 w-4 text-brand-green" />
            <h2 className="text-sm font-semibold text-foreground uppercase tracking-wide">Results · {result.strategy} · {result.symbol}</h2>
            <span className="ml-auto text-xs text-muted-foreground">{result.start_date} → {result.end_date}</span>
          </div>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
            {[
              { label: 'Total Return',  value: `${(result.total_return * 100).toFixed(2)}%`,  color: metricColor(result.total_return, 'high') },
              { label: 'Sharpe Ratio',  value: result.sharpe_ratio.toFixed(2),                color: metricColor(result.sharpe_ratio, 'high') },
              { label: 'Max Drawdown', value: `${(result.max_drawdown * 100).toFixed(2)}%`,   color: metricColor(result.max_drawdown, 'low') },
              { label: 'Win Rate',     value: `${(result.win_rate * 100).toFixed(1)}%`,        color: metricColor(result.win_rate - 0.5, 'high') },
              { label: 'Total Trades', value: String(result.total_trades),                     color: 'text-foreground' },
            ].map(({ label, value, color }) => (
              <div key={label} className="rounded-2xl border border-border p-4">
                <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground mb-2">{label}</p>
                <p className={`text-xl font-bold tabular-nums ${color}`}>{value}</p>
              </div>
            ))}
          </div>
          {result.sharpe_ratio >= 1.5 && (
            <div className="mt-4 rounded-xl border border-brand-green/20 bg-brand-green/5 px-4 py-3 text-sm text-brand-green font-medium flex items-center gap-2">
              <TrendingUp className="h-4 w-4" />
              Sharpe ≥ 1.5 — strategy meets live-trading threshold
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
