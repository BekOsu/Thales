'use client';

import { useEffect, useState, useCallback } from 'react';
import { AlertTriangle, Wallet, RefreshCw } from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { useApiHeaders } from '@/hooks/useApiHeaders';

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

const API = process.env.NEXT_PUBLIC_ORCHESTRATOR_URL ?? 'http://localhost:8000';

export function PortfolioPanel() {
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const headers = useApiHeaders();

  const fetchPortfolio = useCallback(async () => {
    try {
      setError(null);
      const res = await fetch(`${API}/api/v1/trading/portfolio`, { headers });
      if (!res.ok) throw new Error(`Failed to fetch portfolio: ${res.statusText}`);
      setPortfolio(await res.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load portfolio');
    } finally {
      setLoading(false);
    }
  }, [headers]);

  useEffect(() => {
    fetchPortfolio();
    const id = setInterval(fetchPortfolio, 30_000);
    return () => clearInterval(id);
  }, [fetchPortfolio]);

  if (error) {
    return (
      <Card className="p-6 h-full">
        <div className="flex items-center gap-2 mb-5">
          <Wallet className="h-4 w-4 text-brand-green" />
          <h2 className="text-sm font-semibold text-foreground uppercase tracking-wide">Portfolio</h2>
        </div>
        <div className="flex items-center gap-2 text-destructive text-sm bg-destructive/10 px-3 py-3 rounded-lg">
          <AlertTriangle className="h-4 w-4 shrink-0" />{error}
        </div>
      </Card>
    );
  }

  if (loading || !portfolio) {
    return (
      <Card className="p-6 h-full">
        <div className="flex items-center gap-2 mb-5">
          <Wallet className="h-4 w-4 text-brand-green" />
          <h2 className="text-sm font-semibold text-foreground uppercase tracking-wide">Portfolio</h2>
        </div>
        <div className="py-12 text-center">
          <RefreshCw className="h-8 w-8 mx-auto mb-3 text-muted-foreground/30 animate-spin" />
          <p className="text-sm text-muted-foreground">Loading portfolio…</p>
        </div>
      </Card>
    );
  }

  const pnl = portfolio.total_value - 10000;
  const pnlPercent = (pnl / 10000) * 100;

  return (
    <Card className="p-6 h-full">
      <div className="flex items-center gap-2 mb-5">
        <Wallet className="h-4 w-4 text-brand-green" />
        <h2 className="text-sm font-semibold text-foreground uppercase tracking-wide">Portfolio</h2>
        <span className="text-xs text-muted-foreground ml-auto">30s refresh</span>
      </div>

      <div className="space-y-4 mb-6">
        {[
          { label: 'Cash Balance', value: `$${portfolio.cash_balance.toLocaleString(undefined, { maximumFractionDigits: 2 })}`, color: 'text-foreground' },
          { label: 'Total Value',  value: `$${portfolio.total_value.toLocaleString(undefined, { maximumFractionDigits: 2 })}`,  color: 'text-foreground' },
        ].map(({ label, value, color }) => (
          <div key={label}>
            <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground mb-1">{label}</p>
            <p className={`text-2xl font-bold tabular-nums ${color}`}>{value}</p>
          </div>
        ))}
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground mb-1">Unrealized P&amp;L</p>
          <p className={`text-2xl font-bold tabular-nums ${pnl >= 0 ? 'text-trade-up' : 'text-trade-down'}`}>
            {pnl >= 0 ? '+' : ''}{pnl.toLocaleString(undefined, { maximumFractionDigits: 2 })}
          </p>
          <p className={`text-xs mt-0.5 ${pnl >= 0 ? 'text-trade-up' : 'text-trade-down'}`}>
            {pnlPercent >= 0 ? '+' : ''}{pnlPercent.toFixed(2)}%
          </p>
        </div>
      </div>

      {portfolio.positions.length > 0 && (
        <div className="pt-4 border-t border-border">
          <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground mb-3">Open Positions</p>
          <div className="space-y-2">
            {portfolio.positions.map((pos) => (
              <div key={pos.symbol} className="flex items-center justify-between p-3 bg-muted/60 rounded-xl">
                <div className="min-w-0">
                  <p className="font-semibold text-foreground text-sm font-mono">{pos.symbol}</p>
                  <p className="text-xs text-muted-foreground">{pos.quantity} @ ${pos.average_price.toFixed(2)}</p>
                </div>
                <div className="text-right ml-4">
                  <p className="text-xs text-foreground font-medium">${pos.current_price.toFixed(2)}</p>
                  <p className={`text-xs font-semibold ${pos.unrealized_pnl >= 0 ? 'text-trade-up' : 'text-trade-down'}`}>
                    {pos.unrealized_pnl >= 0 ? '+' : ''}{pos.unrealized_pnl.toLocaleString(undefined, { maximumFractionDigits: 2 })}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </Card>
  );
}
