'use client';

import { useEffect, useRef, useState } from 'react';
import { createChart, ISeriesApi, UTCTimestamp } from 'lightweight-charts';
import { AlertTriangle, TrendingUp } from 'lucide-react';

interface CandlestickChartProps {
  symbol: string;
}

interface OHLCVCandle {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

interface OHLCVResponse {
  candles: OHLCVCandle[];
}

const API = process.env.NEXT_PUBLIC_ORCHESTRATOR_URL ?? 'http://localhost:8000';

const HEADERS = {
  'Content-Type': 'application/json',
  'X-User-ID': 'demo-user',
  'X-Subscription-Tier': 'starter',
};

export function CandlestickChart({ symbol }: CandlestickChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<ReturnType<typeof createChart> | null>(null);
  const seriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!containerRef.current) return;

    const fetchAndRender = async () => {
      try {
        setLoading(true);
        setError(null);

        const res = await fetch(
          `${API}/api/v1/trading/market/${symbol}/ohlcv?timeframe=1h&limit=100`,
          { headers: HEADERS }
        );

        if (!res.ok) {
          throw new Error(`Failed to fetch OHLCV: ${res.statusText}`);
        }

        const data: OHLCVResponse = await res.json();

        if (!containerRef.current) return;

        // Create chart if not already created
        if (!chartRef.current) {
          chartRef.current = createChart(containerRef.current, {
            layout: {
              background: { color: '#030712' },
              textColor: '#9ca3af',
            },
            grid: {
              vertLines: { color: '#111827' },
              horzLines: { color: '#111827' },
            },
            width: containerRef.current.clientWidth,
            height: 400,
            timeScale: {
              timeVisible: true,
              secondsVisible: false,
            },
          });

          seriesRef.current = chartRef.current.addCandlestickSeries({
            upColor: '#10b981',
            downColor: '#ef4444',
            borderUpColor: '#10b981',
            borderDownColor: '#ef4444',
            wickUpColor: '#10b981',
            wickDownColor: '#ef4444',
          });
        }

        // Map OHLCV data to lightweight-charts format
        const chartData = data.candles.map((candle) => ({
          time: Math.floor(new Date(candle.timestamp).getTime() / 1000) as UTCTimestamp,
          open: candle.open,
          high: candle.high,
          low: candle.low,
          close: candle.close,
        }));

        // Set data
        if (seriesRef.current) {
          seriesRef.current.setData(chartData);
          chartRef.current?.timeScale().fitContent();
        }

        setLoading(false);
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Failed to load chart data');
        setLoading(false);
      }
    };

    fetchAndRender();

    // Handle window resize
    const handleResize = () => {
      if (containerRef.current && chartRef.current) {
        const width = containerRef.current.clientWidth;
        chartRef.current.applyOptions({ width });
      }
    };

    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, [symbol]);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (chartRef.current) {
        chartRef.current.remove();
        chartRef.current = null;
        seriesRef.current = null;
      }
    };
  }, []);

  if (error) {
    return (
      <div className="w-full h-96 bg-gray-900 border border-gray-800 rounded-xl p-6 flex flex-col items-center justify-center">
        <AlertTriangle className="w-10 h-10 mb-3 text-red-400" />
        <p className="text-sm text-red-400">{error}</p>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="w-full h-96 bg-gray-900 border border-gray-800 rounded-xl p-6 flex flex-col items-center justify-center">
        <TrendingUp className="w-10 h-10 mb-3 text-gray-700 animate-pulse" />
        <p className="text-sm text-gray-600">Loading chart...</p>
      </div>
    );
  }

  return <div ref={containerRef} className="w-full" />;
}
