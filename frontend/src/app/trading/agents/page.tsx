'use client';

import { useState, useEffect, useCallback } from 'react';
import { Bot, RefreshCw, Shield, Zap, Activity, TrendingUp, TrendingDown } from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { useApiHeaders } from '@/hooks/useApiHeaders';

const API = process.env.NEXT_PUBLIC_ORCHESTRATOR_URL ?? 'http://localhost:8000';

interface AgentsStatus {
  portfolio: {
    capital: number;
    daily_pnl: number;
    total_pnl: number;
    drawdown_pct: number;
    open_positions: number;
    total_trades: number;
    win_rate: number;
  };
  risk: {
    can_trade: boolean;
    trades_today: number;
    consecutive_losses: number;
    max_leverage: number;
  };
  llm: { daily_cost_usd?: number; budget_usd?: number } | null;
  hitl_pending: number;
}

function MetricRow({ label, value, highlight }: { label: string; value: string; highlight?: 'up' | 'down' }) {
  return (
    <div className="flex justify-between items-center text-sm py-1.5 border-b border-border/50 last:border-0">
      <span className="text-muted-foreground">{label}</span>
      <span className={`font-mono font-medium ${highlight === 'up' ? 'text-trade-up' : highlight === 'down' ? 'text-trade-down' : 'text-foreground'}`}>{value}</span>
    </div>
  );
}

export default function AgentsPage() {
  const [status, setStatus]   = useState<AgentsStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError]     = useState<string | null>(null);
  const headers = useApiHeaders();

  const fetchStatus = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API}/api/v1/trading/agents/status`, { headers });
      if (!res.ok) throw new Error(`Status ${res.status}`);
      setStatus(await res.json());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not reach AI agents service');
    } finally {
      setLoading(false);
    }
  }, [headers]);

  useEffect(() => { fetchStatus(); }, [fetchStatus]);

  return (
    <div className="animate-fade-up">
      <div className="mb-8 flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">AI Agents</h1>
          <p className="text-sm text-muted-foreground mt-1">LangGraph autonomous trading agents · paper trading mode</p>
        </div>
        <Button variant="secondary" size="sm" onClick={fetchStatus} disabled={loading}>
          <RefreshCw className={`h-3.5 w-3.5 mr-1.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
        </Button>
      </div>

      {error ? (
        <Card className="p-6 border-destructive/20 bg-destructive/5">
          <div className="flex items-start gap-3">
            <Bot className="h-5 w-5 text-destructive shrink-0 mt-0.5" />
            <div>
              <p className="text-sm font-semibold text-foreground">Agent service error</p>
              <p className="text-xs text-muted-foreground mt-0.5">{error}</p>
            </div>
          </div>
        </Card>
      ) : loading ? (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {[...Array(3)].map((_, i) => <div key={i} className="rounded-2xl border border-border h-48 animate-pulse bg-muted" />)}
        </div>
      ) : status ? (
        <div className="space-y-6">
          {/* Status banner */}
          <Card className={`p-5 ${status.risk.can_trade ? 'border-brand-green/20 bg-brand-green/5' : 'border-amber-500/20 bg-amber-500/5'}`}>
            <div className="flex items-center gap-3">
              <div className={`flex h-10 w-10 items-center justify-center rounded-xl ${status.risk.can_trade ? 'bg-brand-green/10' : 'bg-amber-500/10'}`}>
                <Bot className={`h-5 w-5 ${status.risk.can_trade ? 'text-brand-green' : 'text-amber-600'}`} />
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <p className="text-sm font-semibold text-foreground">Trading Agent</p>
                  <span className={`h-2 w-2 rounded-full inline-block ${status.risk.can_trade ? 'bg-trade-up' : 'bg-amber-500'}`} />
                  <span className="text-xs text-muted-foreground">{status.risk.can_trade ? 'Ready to trade' : 'Risk limit active'}</span>
                </div>
                <p className="text-xs text-muted-foreground mt-0.5">
                  {status.hitl_pending > 0 ? `${status.hitl_pending} HITL decision${status.hitl_pending > 1 ? 's' : ''} pending` : 'No pending approvals'}
                  {status.risk.trades_today > 0 && ` · ${status.risk.trades_today} trades today`}
                </p>
              </div>
              <span className="px-2.5 py-1 rounded-full bg-amber-500/10 text-amber-600 text-xs font-semibold border border-amber-500/20">PAPER</span>
            </div>
          </Card>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Portfolio */}
            <Card className="p-5">
              <div className="flex items-center gap-2 mb-4">
                <Activity className="h-4 w-4 text-brand-green" />
                <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">Portfolio</p>
              </div>
              <div className="mb-4">
                <p className="text-2xl font-bold tabular-nums text-foreground">${status.portfolio.capital.toLocaleString()}</p>
                <p className="text-xs text-muted-foreground mt-0.5">Starting capital</p>
              </div>
              <MetricRow label="Daily P&L"    value={`${status.portfolio.daily_pnl >= 0 ? '+' : ''}$${status.portfolio.daily_pnl.toFixed(2)}`} highlight={status.portfolio.daily_pnl >= 0 ? 'up' : 'down'} />
              <MetricRow label="Total P&L"    value={`${status.portfolio.total_pnl >= 0 ? '+' : ''}$${status.portfolio.total_pnl.toFixed(2)}`}  highlight={status.portfolio.total_pnl >= 0 ? 'up' : 'down'} />
              <MetricRow label="Drawdown"     value={`${(status.portfolio.drawdown_pct * 100).toFixed(2)}%`} highlight={status.portfolio.drawdown_pct > 0.05 ? 'down' : undefined} />
              <MetricRow label="Open positions" value={String(status.portfolio.open_positions)} />
              <MetricRow label="Total trades"   value={String(status.portfolio.total_trades)} />
              <MetricRow label="Win rate"       value={`${(status.portfolio.win_rate * 100).toFixed(1)}%`} highlight={status.portfolio.win_rate > 0.5 ? 'up' : 'down'} />
            </Card>

            {/* Risk */}
            <Card className="p-5">
              <div className="flex items-center gap-2 mb-4">
                <Shield className="h-4 w-4 text-brand-green" />
                <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">Risk Monitor</p>
              </div>
              <div className="mb-4 flex items-center gap-2">
                {status.risk.can_trade
                  ? <><TrendingUp className="h-4 w-4 text-trade-up" /><span className="text-sm font-semibold text-trade-up">Cleared to trade</span></>
                  : <><TrendingDown className="h-4 w-4 text-trade-down" /><span className="text-sm font-semibold text-trade-down">Trading halted</span></>
                }
              </div>
              <MetricRow label="Trades today"       value={String(status.risk.trades_today)} />
              <MetricRow label="Consecutive losses" value={String(status.risk.consecutive_losses)} highlight={status.risk.consecutive_losses > 3 ? 'down' : undefined} />
              <MetricRow label="Max leverage"       value={`${status.risk.max_leverage}×`} />
            </Card>

            {/* LLM budget */}
            <Card className="p-5">
              <div className="flex items-center gap-2 mb-4">
                <Zap className="h-4 w-4 text-brand-green" />
                <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">LLM Budget</p>
              </div>
              {status.llm ? (
                <>
                  <p className="text-2xl font-bold tabular-nums text-foreground mb-1">
                    ${(status.llm.daily_cost_usd ?? 0).toFixed(3)}
                  </p>
                  <p className="text-xs text-muted-foreground mb-4">spent today</p>
                  {status.llm.budget_usd && (
                    <div>
                      <div className="flex justify-between text-xs text-muted-foreground mb-1.5">
                        <span>Daily budget</span><span>${status.llm.budget_usd}</span>
                      </div>
                      <div className="h-1.5 w-full rounded-full bg-muted overflow-hidden">
                        <div
                          className="h-full rounded-full bg-brand-green transition-all duration-500"
                          style={{ width: `${Math.min(((status.llm.daily_cost_usd ?? 0) / status.llm.budget_usd) * 100, 100)}%` }}
                        />
                      </div>
                    </div>
                  )}
                </>
              ) : (
                <p className="text-sm text-muted-foreground">No LLM cost data</p>
              )}
            </Card>
          </div>
        </div>
      ) : null}
    </div>
  );
}
