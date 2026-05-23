'use client';

import { useEffect, useState } from 'react';
import { AlertTriangle, Wallet, RefreshCw } from 'lucide-react';
import { Card } from '@/components/ui/Card';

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

const HEADERS = {
  'Content-Type': 'application/json',
  'X-User-ID': 'demo-user',
  'X-Subscription-Tier': 'starter',
};

export function PortfolioPanel() {
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchPortfolio = async () => {
    try {
      setError(null);
      const res = await fetch(`${API}/api/v1/trading/portfolio`, { headers: HEADERS });

      if (!res.ok) {
        throw new Error(`Failed to fetch portfolio: ${res.statusText}`);
      }

      const data: Portfolio = await res.json();
      setPortfolio(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load portfolio');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchPortfolio();
    const id = setInterval(fetchPortfolio, 30_000);
    return () => clearInterval(id);
  }, []);

  if (error) {
    return (
      <Card className="p-6">
        <div className="flex items-center gap-2 mb-5">
          <Wallet className="w-4 h-4 text-orange-400" />
          <h2 className="font-semibold text-white text-sm uppercase tracking-wide">Portfolio</h2>
        </div>
        <div className="flex items-center gap-2 text-red-400 text-sm bg-red-950/30 px-3 py-3 rounded-lg">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          {error}
        </div>
      </Card>
    );
  }

  if (loading || !portfolio) {
    return (
      <Card className="p-6">
        <div className="flex items-center gap-2 mb-5">
          <Wallet className="w-4 h-4 text-orange-400" />
          <h2 className="font-semibold text-white text-sm uppercase tracking-wide">Portfolio</h2>
        </div>
        <div className="py-12 text-center">
          <RefreshCw className="w-10 h-10 mx-auto mb-3 text-gray-700 animate-spin" />
          <p className="text-sm text-gray-600">Loading portfolio...</p>
        </div>
      </Card>
    );
  }

  const pnl = portfolio.total_value - 10000;
  const pnlPercent = (pnl / 10000) * 100;

  return (
    <Card className="p-6">
      <div className="flex items-center gap-2 mb-5">
        <Wallet className="w-4 h-4 text-orange-400" />
        <h2 className="font-semibold text-white text-sm uppercase tracking-wide">Portfolio</h2>
        <span className="text-xs text-gray-600 ml-auto">30s refresh</span>
      </div>

      <div className="space-y-4 mb-6">
        <div>
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-1">Cash Balance</p>
          <p className="text-2xl font-bold text-white tabular-nums">
            ${portfolio.cash_balance.toLocaleString(undefined, { maximumFractionDigits: 2 })}
          </p>
        </div>

        <div>
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-1">Total Value</p>
          <p className="text-2xl font-bold text-white tabular-nums">
            ${portfolio.total_value.toLocaleString(undefined, { maximumFractionDigits: 2 })}
          </p>
        </div>

        <div>
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-1">Unrealized P&L</p>
          <p className={`text-2xl font-bold tabular-nums ${pnl >= 0 ? 'text-green-400' : 'text-red-400'}`}>
            {pnl >= 0 ? '+' : ''}{pnl.toLocaleString(undefined, { maximumFractionDigits: 2 })}
          </p>
          <p className={`text-xs mt-1 ${pnl >= 0 ? 'text-green-600' : 'text-red-600'}`}>
            {pnlPercent >= 0 ? '+' : ''}{pnlPercent.toFixed(2)}%
          </p>
        </div>
      </div>

      {portfolio.positions.length > 0 && (
        <div className="pt-4 border-t border-gray-800">
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-3 font-medium">Open Positions</p>
          <div className="space-y-2">
            {portfolio.positions.map((pos) => (
              <div key={pos.symbol} className="flex items-center justify-between p-2 bg-gray-800/30 rounded">
                <div className="min-w-0">
                  <p className="font-medium text-white text-sm font-mono">{pos.symbol}</p>
                  <p className="text-xs text-gray-500">
                    {pos.quantity} @ ${pos.average_price.toFixed(2)}
                  </p>
                </div>
                <div className="text-right ml-4">
                  <p className="text-xs text-gray-400">
                    ${pos.current_price.toFixed(2)}
                  </p>
                  <p className={`text-xs font-medium ${pos.unrealized_pnl >= 0 ? 'text-green-400' : 'text-red-400'}`}>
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
