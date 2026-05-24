import { ArbitrageStream } from '@/components/trading/ArbitrageStream';
import { Card } from '@/components/ui/Card';
import { Zap, Info } from 'lucide-react';

export default function ArbitragePage() {
  return (
    <div className="animate-fade-up">
      <div className="mb-8">
        <h1 className="text-2xl font-bold tracking-tight text-foreground">Arbitrage</h1>
        <p className="text-sm text-muted-foreground mt-1">Real-time cross-exchange and triangular opportunities</p>
      </div>

      <Card className="p-5 mb-6 border-brand-green/20 bg-brand-green/5">
        <div className="flex items-start gap-3">
          <Info className="h-4 w-4 text-brand-green mt-0.5 shrink-0" />
          <div>
            <p className="text-sm font-medium text-foreground">How arbitrage detection works</p>
            <p className="text-xs text-muted-foreground mt-0.5">
              The arbitrage-scanner service monitors price spreads across Binance, Bybit, and OKX via Redis pub/sub.
              Opportunities appear below in real time when a profitable spread is detected after fees.
            </p>
          </div>
        </div>
      </Card>

      <ArbitrageStream />
    </div>
  );
}
