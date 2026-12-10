"use client";

import * as React from "react";
import { motion } from "motion/react";
import { cn } from "@/lib/utils";

const CORBEL_EXPO: [number, number, number, number] = [0.16, 1, 0.3, 1];

export interface CorbelPageHeaderProps {
  eyebrow: string;
  title: string;
  description?: React.ReactNode;
  badge?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}

export function CorbelPageHeader({
  eyebrow,
  title,
  description,
  badge,
  actions,
  className,
}: CorbelPageHeaderProps) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, ease: CORBEL_EXPO }}
      className={cn(
        "flex flex-col gap-3 border-b border-border pb-4 sm:flex-row sm:items-end sm:justify-between",
        className,
      )}
    >
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">
            {eyebrow}
          </p>
          {badge}
        </div>
        <h1 className="mt-1 text-2xl font-semibold tracking-[-0.025em] text-foreground">
          {title}
        </h1>
        {description && (
          <p className="mt-1 max-w-2xl text-sm text-muted-foreground">{description}</p>
        )}
      </div>
      {actions && (
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {actions}
        </div>
      )}
    </motion.div>
  );
}

export interface CorbelSegmentedItem<T extends string> {
  id: T;
  label: string;
  count?: number;
}

export interface CorbelSegmentedControlProps<T extends string> {
  items: CorbelSegmentedItem<T>[];
  value: T;
  onChange: (value: T) => void;
  ariaLabel: string;
  size?: "sm" | "md";
  className?: string;
}

export function CorbelSegmentedControl<T extends string>({
  items,
  value,
  onChange,
  ariaLabel,
  size = "md",
  className,
}: CorbelSegmentedControlProps<T>) {
  const layoutId = React.useId();
  const activeIdx = Math.max(
    0,
    items.findIndex((item) => item.id === value),
  );

  const onKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const nextIdx =
      (activeIdx + (e.key === "ArrowRight" ? 1 : items.length - 1)) %
      items.length;
    const nextItem = items[nextIdx];
    if (nextItem) {
      onChange(nextItem.id);
      const btns = e.currentTarget.querySelectorAll("button");
      btns[nextIdx]?.focus();
    }
  };

  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      onKeyDown={onKeyDown}
      className={cn(
        "inline-flex flex-wrap items-center gap-0.5 rounded-full border border-border bg-muted p-1",
        className,
      )}
    >
      {items.map((item, idx) => {
        const active = item.id === value;
        return (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={active}
            tabIndex={idx === activeIdx ? 0 : -1}
            onClick={() => onChange(item.id)}
            className={cn(
              "relative inline-flex items-center justify-center gap-1.5 rounded-full font-medium transition-colors cursor-pointer whitespace-nowrap",
              size === "sm" ? "h-7 px-3 text-xs" : "h-8 px-3.5 text-xs",
              active ? "text-foreground" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {active && (
              <motion.span
                layoutId={`${layoutId}-pill`}
                transition={{ duration: 0.25, ease: CORBEL_EXPO }}
                className="absolute inset-0 rounded-full bg-card shadow-xs ring-1 ring-inset ring-border"
              />
            )}
            <span className="relative z-10">{item.label}</span>
            {item.count !== undefined && (
              <span
                className={cn(
                  "relative z-10 rounded-full px-1.5 py-0.5 font-mono text-[10px] font-semibold leading-none tabular-nums",
                  active
                    ? "bg-primary text-primary-foreground"
                    : "bg-secondary text-secondary-foreground",
                )}
              >
                {item.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

export interface CorbelMetricCardProps {
  label: string;
  value: React.ReactNode;
  secondary?: React.ReactNode;
  badge?: React.ReactNode;
  footer?: React.ReactNode;
  surface?: "default" | "accent" | "subtle";
  className?: string;
}

export function CorbelMetricCard({
  label,
  value,
  secondary,
  badge,
  footer,
  surface = "default",
  className,
}: CorbelMetricCardProps) {
  return (
    <div
      className={cn(
        "flex flex-col justify-between rounded-xl border p-5 transition-shadow duration-200 hover:shadow-sm",
        surface === "accent"
          ? "border-primary/25 bg-accent/60"
          : surface === "subtle"
            ? "border-border bg-muted/60"
            : "border-border bg-card shadow-xs",
        className,
      )}
    >
      <div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            {label}
          </span>
          {badge}
        </div>
        <div className="mt-2.5 flex items-baseline justify-between gap-2">
          <span className="font-mono text-2xl font-semibold tracking-tight text-card-foreground tabular-nums">
            {value}
          </span>
          {secondary && (
            <span className="font-mono text-xs text-muted-foreground tabular-nums">
              {secondary}
            </span>
          )}
        </div>
      </div>
      {footer && (
        <div className="mt-3.5 border-t border-dashed border-border pt-2.5 font-mono text-[11px] text-muted-foreground">
          {footer}
        </div>
      )}
    </div>
  );
}

export function CorbelEmptyState({
  icon: Icon,
  title,
  description,
  action,
  className,
}: {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  description: string;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center rounded-xl border border-dashed border-border bg-card px-6 py-12 text-center",
        className,
      )}
    >
      <div className="flex h-11 w-11 items-center justify-center rounded-full border border-border bg-muted text-muted-foreground">
        <Icon className="h-5 w-5" />
      </div>
      <h3 className="mt-3 text-sm font-semibold text-foreground">{title}</h3>
      <p className="mt-1 max-w-sm text-xs leading-relaxed text-muted-foreground">
        {description}
      </p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
