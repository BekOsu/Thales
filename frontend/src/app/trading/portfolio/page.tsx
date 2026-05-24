'use client';

import { useState, useEffect, useCallback } from 'react';
import { BarChart2, TrendingUp, TrendingDown, RefreshCw, DollarSign } from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';

const API = process.env.NEXT_PUBLIC_ORCHESTRATOR_URL ?? 'http://localhost:8000';
const HEADERS = { 'Content-Type': 'application/json', 'X-User-ID': 'demo-user', 'X-Subscription-Tier': 'starter' };

interface Position {
  symbol: string;
  quantity: number;
  average_price: number;
  current_price: number;
  unrealized_pnl: number;
}
interface Portfolio {
  cash_balance: number;
  total_value: number;
  positions: Position[];
}

function StatTile({ label, value, sub, positive }: { label: string; value: string; sub?: string; positive?: boolean }) {
  return (
    <div className="rounded-2xl border border-border p-5">
      <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground mb-2">{label}</p>
      <p className={`text-2xl font-bold tabular-nums tracking-tight ${positive === true ? 'text-trade-up' : positive === false ? 'text-trade-down' : 'text-foreground'}`}>
        {value}
      </p>
      {sub && <p className="text-xs text-muted-foreground mt-0.5">{sub}</p>}
    </div>
  );
}

export default function PortfolioPage() {
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [loading, setLoading] = useState(true);
  const [lastUpdate, setLastUpdate] = useState<Date | null>(null);

  const fetchPortfolio = useCallback(async () => {
    try {
      const res = await fetch(`${API}/api/v1/trading/portfolio`, { headers: HEADERS });
      if (!res.ok) return;
      const data = await res.json();
      setPortfolio(data);
      setLastUpdate(new Date());
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchPortfolio();
    const id = setInterval(fetchPortfolio, 30_000);
    return () => clearInterval(id);
  }, [fetchPortfolio]);

  const totalPnl = portfolio?.positions?.reduce((s, p) => s + p.unrealized_pnl, 0) ?? 0;
  const invested = (portfolio?.total_value ?? 0) - (portfolio?.cash_balance ?? 0);

  return (
    <div className="animate-fade-up">
      <div className="mb-8 flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">Portfolio</h1>
          <p className="text-sm text-muted-foreground mt-1">Paper trading account · demo-user</p>
        </div>
        <div className="flex items-center gap-3">
          {lastUpdate && <span className="text-xs text-muted-foreground">Updated {lastUpdate.toLocaleTimeString()}</span>}
          <Button variant="secondary" size="sm" onClick={fetchPortfolio}>
            <RefreshCw className="h-3.5 w-3.5 mr-1.5" /> Refresh
          </Button>
        </div>
      </div>

      {loading ? (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
          {[...Array(4)].map((_, i) => <div key={i} className="rounded-2xl border border-border p-5 h-24 animate-pulse bg-muted" />)}
        </div>
      ) : portfolio ? (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
            <StatTile label="Cash Balance"  value={`$${portfolio.cash_balance.toLocaleString()}`} />
            <StatTile label="Total Value"   value={`$${portfolio.total_value.toLocaleString()}`} />
            <StatTile label="Invested"      value={`$${invested.toLocaleString()}`} />
            <StatTile label="Unrealized P&L" value={`${totalPnl >= 0 ? '+' : ''}$${totalPnl.toFixed(2)}`} positive={totalPnl >= 0} />
          </div>

          <Card className="p-6">
            <div className="flex items-center gap-2 mb-5">
              <BarChart2 className="h-4 w-4 text-brand-green" />
              <h2 className="text-sm font-semibold text-foreground uppercase tracking-wide">Open Positions</h2>
              <span className="ml-auto text-xs text-muted-foreground">{portfolio.positions?.length ?? 0} positions</span>
            </div>

            {(!portfolio.positions || portfolio.positions.length === 0) ? (
              <div className="py-16 text-center">
                <DollarSign className="h-10 w-10 mx-auto mb-3 text-muted-foreground/30" />
                <p className="text-sm text-muted-foreground">No open positions</p>
              </div>
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border">
                    {['Symbol', 'Quantity', 'Avg Price', 'Current', 'P&L', 'Return'].map(h => (
                      <th key={h} className="py-3 px-4 text-xs font-semibold text-muted-foreground uppercase tracking-wide text-left last:text-right">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {portfolio.positions.map(pos => {
                    const ret = pos.average_price > 0 ? ((pos.current_price - pos.average_price) / pos.average_price) * 100 : 0;
                    const up = pos.unrealized_pnl >= 0;
                    return (
                      <tr key={pos.symbol} className="border-b border-border/50 hover:bg-muted/40 transition-colors">
                        <td className="py-3 px-4 font-mono font-semibold text-foreground">{pos.symbol}</td>
                        <td className="py-3 px-4 tabular-nums text-foreground">{pos.quantity}</td>
                        <td className="py-3 px-4 tabular-nums text-foreground">${pos.average_price.toLocaleString()}</td>
                        <td className="py-3 px-4 tabular-nums text-foreground">${pos.current_price.toLocaleString()}</td>
                        <td className={`py-3 px-4 tabular-nums font-medium ${up ? 'text-trade-up' : 'text-trade-down'}`}>
                          {up ? '+' : ''}${pos.unrealized_pnl.toFixed(2)}
                        </td>
                        <td className={`py-3 px-4 tabular-nums text-right text-xs font-medium ${up ? 'text-trade-up' : 'text-trade-down'}`}>
                          {up ? '+' : ''}{ret.toFixed(2)}%
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </Card>
        </>
      ) : (
        <p className="text-sm text-muted-foreground">Failed to load portfolio.</p>
      )}
    </div>
  );
}
