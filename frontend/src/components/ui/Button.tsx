import { cn } from '@/lib/utils';

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'ghost';
  size?: 'sm' | 'md';
}

export function Button({ className, variant = 'primary', size = 'md', children, ...props }: ButtonProps) {
  return (
    <button
      className={cn(
        'inline-flex items-center justify-center rounded-xl font-semibold transition-all active:scale-[0.98] disabled:opacity-50 disabled:cursor-not-allowed',
        size === 'md' && 'px-4 py-2.5 text-sm',
        size === 'sm' && 'px-3 py-1.5 text-xs',
        variant === 'primary'   && 'bg-brand-green text-brand-green-foreground hover:opacity-90 shadow-sm',
        variant === 'secondary' && 'bg-secondary text-secondary-foreground border border-border hover:bg-muted',
        variant === 'ghost'     && 'text-muted-foreground hover:bg-muted hover:text-foreground',
        className
      )}
      {...props}
    >
      {children}
    </button>
  );
}
