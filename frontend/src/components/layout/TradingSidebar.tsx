'use client';

import { useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useSession, signIn, signOut } from 'next-auth/react';
import { useCurrentUser } from '@/hooks/useCurrentUser';
import {
  TrendingUp,
  BarChart2,
  Zap,
  Activity,
  FlaskConical,
  Bot,
  Menu,
  X,
  Circle,
  LogIn,
  LogOut,
  User,
} from 'lucide-react';
import { cn } from '@/lib/utils';

const nav = [
  { label: 'Trading',     href: '/trading',           icon: TrendingUp   },
  { label: 'Portfolio',   href: '/trading/portfolio',  icon: BarChart2    },
  { label: 'Arbitrage',   href: '/trading/arbitrage',  icon: Zap          },
  { label: 'Signals',     href: '/trading/signals',    icon: Activity     },
  { label: 'Backtesting', href: '/trading/backtest',   icon: FlaskConical },
  { label: 'AI Agents',   href: '/trading/agents',     icon: Bot          },
];

export function TradingSidebar() {
  const pathname = usePathname();
  const [open, setOpen] = useState(true);
  const { data: session } = useSession();
  const currentUser = useCurrentUser();

  function isActive(href: string) {
    if (href === '/trading') return pathname === '/trading';
    return pathname.startsWith(href);
  }

  return (
    <aside
      className={cn(
        'flex flex-col border-r border-border bg-background transition-all duration-300 ease-in-out shrink-0',
        open ? 'w-60' : 'w-20'
      )}
    >
      {/* Brand */}
      <div className="flex h-14 shrink-0 items-center justify-between border-b border-border px-5">
        <div className={cn('flex items-center gap-2.5 min-w-0 overflow-hidden transition-opacity duration-300', !open && 'opacity-0 pointer-events-none')}>
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-brand-green text-brand-green-foreground shrink-0">
            <TrendingUp className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <span className="text-sm font-bold tracking-tight text-foreground whitespace-nowrap">Thales</span>
            <p className="text-[10px] text-muted-foreground whitespace-nowrap truncate">
              Trading Intelligence
            </p>
          </div>
        </div>
        <button
          onClick={() => setOpen(v => !v)}
          className="flex h-8 w-8 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted transition-colors shrink-0 ml-2"
          aria-label={open ? 'Collapse sidebar' : 'Expand sidebar'}
        >
          {open ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
        </button>
      </div>

      {/* Nav */}
      <nav className="flex flex-1 flex-col gap-0.5 overflow-y-auto p-3">
        <div className="space-y-0.5">
          {nav.map(({ label, href, icon: Icon }) => {
            const active = isActive(href);
            return (
              <Link
                key={href}
                href={href}
                title={!open ? label : undefined}
                className={cn(
                  'group flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-all duration-150 min-w-0',
                  open ? 'justify-start' : 'justify-center',
                  active
                    ? 'bg-brand-green/10 text-brand-green'
                    : 'text-muted-foreground hover:bg-muted hover:text-foreground'
                )}
              >
                <Icon className={cn('h-4 w-4 shrink-0 transition-colors', active ? 'text-brand-green' : 'text-muted-foreground group-hover:text-foreground')} />
                <span className={cn('flex-1 transition-all duration-300 whitespace-nowrap overflow-hidden', open ? '' : 'hidden w-0')}>
                  {label}
                </span>
              </Link>
            );
          })}
        </div>
      </nav>

      {/* Auth footer */}
      <div className="border-t border-border p-3 space-y-1">
        {session?.user ? (
          <div className={cn('flex items-center gap-2 px-3 py-2 min-w-0', !open && 'justify-center')}>
            <User className="h-4 w-4 text-muted-foreground shrink-0" />
            <div className={cn('flex-1 min-w-0 transition-all duration-300', !open && 'hidden w-0')}>
              <p className="text-xs font-medium text-foreground truncate">
                {session.user.name ?? session.user.email}
              </p>
              {currentUser && (
                <p className="text-[10px] text-muted-foreground">
                  {currentUser.credits_balance} cr · {currentUser.subscription_tier}
                </p>
              )}
            </div>
            <button
              onClick={() => signOut()}
              title="Sign out"
              className={cn('text-muted-foreground hover:text-foreground transition-colors shrink-0', open ? '' : 'hidden')}
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        ) : (
          <button
            onClick={() => signIn('keycloak')}
            title="Sign in"
            className={cn(
              'flex items-center gap-2 w-full px-3 py-2 rounded-lg text-sm text-muted-foreground hover:bg-muted hover:text-foreground transition-colors',
              !open && 'justify-center'
            )}
          >
            <LogIn className="h-4 w-4 shrink-0" />
            <span className={cn('transition-all duration-300', !open && 'hidden w-0')}>Sign In</span>
          </button>
        )}
        <div className={cn('flex items-center gap-2 px-3 py-1 min-w-0 overflow-hidden transition-opacity duration-300', !open && 'opacity-0 pointer-events-none')}>
          <Circle className="h-2 w-2 fill-current text-trade-up shrink-0" />
          <span className="text-xs text-muted-foreground truncate">All services online</span>
        </div>
      </div>
    </aside>
  );
}
