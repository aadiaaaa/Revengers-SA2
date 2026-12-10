import { useEffect, useId, useMemo, useState } from 'react';
import { animate, motion, useReducedMotion } from 'motion/react';
import { cn } from '@/lib/utils';

const CHART_EASE: [number, number, number, number] = [0.16, 1, 0.3, 1];

export interface TopicBarDatum {
  code: string;
  name: string;
  easy: number;
  medium: number;
  hard: number;
  active_questions: number;
}

export interface HistogramBin {
  label: string;
  count: number;
}

export type HistogramTone = 'emerald' | 'violet' | 'slate';

const HISTOGRAM_PALETTE: Record<
  HistogramTone,
  { fill: string; hoverFill: string; swatchClass: string }
> = {
  emerald: {
    fill: '#0D9488',
    hoverFill: '#0F766E',
    swatchClass: 'bg-[#0D9488]',
  },
  violet: {
    fill: '#7C3AED',
    hoverFill: '#6D28D9',
    swatchClass: 'bg-[#7C3AED]',
  },
  slate: {
    fill: 'var(--chart-2)',
    hoverFill: 'var(--primary)',
    swatchClass: 'bg-[var(--chart-2)]',
  },
};

const TOPIC_COLORS = {
  easy: {
    bar: 'bg-[#D97706] dark:bg-[#F59E0B]',
    dot: 'bg-[#D97706] dark:bg-[#F59E0B]',
    label: 'Easy',
  },
  medium: {
    bar: 'bg-[#2563EB] dark:bg-[#3B82F6]',
    dot: 'bg-[#2563EB] dark:bg-[#3B82F6]',
    label: 'Medium',
  },
  hard: {
    bar: 'bg-[#475569] dark:bg-[#94A3B8]',
    dot: 'bg-[#475569] dark:bg-[#94A3B8]',
    label: 'Hard',
  },
};

function inferPrecision(value: number): number {
  const s = String(value);
  const dot = s.indexOf('.');
  return dot === -1 ? 0 : Math.min(2, s.length - dot - 1);
}

/**
 * Subtle numeric count-up that respects reduced-motion preferences and
 * preserves exact backend decimal precision on completion.
 */
export function AnimatedStatNumber({
  value,
  decimals,
  suffix = '',
  className,
}: {
  value: number | undefined | null;
  decimals?: number;
  suffix?: string;
  className?: string;
}) {
  const reducedMotion = useReducedMotion();
  const safeTarget = typeof value === 'number' && Number.isFinite(value) ? value : null;
  const precision = decimals ?? (safeTarget !== null ? inferPrecision(safeTarget) : 0);
  const [displayValue, setDisplayValue] = useState<number>(safeTarget ?? 0);

  useEffect(() => {
    if (safeTarget === null) return;
    if (reducedMotion) {
      setDisplayValue(safeTarget);
      return;
    }
    const controls = animate(0, safeTarget, {
      duration: 0.65,
      ease: CHART_EASE,
      onUpdate: (latest) => setDisplayValue(latest),
      onComplete: () => setDisplayValue(safeTarget),
    });
    return () => controls.stop();
  }, [safeTarget, reducedMotion]);

  if (safeTarget === null) {
    return <span className={className}>—</span>;
  }

  const formatted =
    precision > 0
      ? displayValue.toFixed(precision)
      : Math.round(displayValue).toLocaleString();

  return (
    <span className={cn('tabular-nums', className)}>
      {formatted}
      {suffix}
    </span>
  );
}

export function TopicDistributionChart({ data }: { data: TopicBarDatum[] }) {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const reducedMotion = useReducedMotion();

  if (data.length === 0) {
    return (
      <div className="flex h-64 items-center justify-center rounded-lg border border-dashed border-border bg-muted/30 text-sm text-muted-foreground">
        No active topic distribution data yet.
      </div>
    );
  }

  const maxTotal = Math.max(...data.map((d) => d.active_questions), 1);
  const gridTicks = [0, 0.25, 0.5, 0.75, 1];
  const hovered = hoveredIdx !== null ? data[hoveredIdx] ?? null : null;

  const formatShare = (part: number, total: number) =>
    total > 0 ? `${((part / total) * 100).toFixed(1)}%` : '0.0%';

  return (
    <div className="relative space-y-4">
      {/* Legend & Active Row Micro-Summary */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border/60 pb-3 text-xs">
        <div className="flex flex-wrap items-center gap-4 text-muted-foreground">
          {(['easy', 'medium', 'hard'] as const).map((level) => (
            <span key={level} className="inline-flex items-center gap-2 font-medium text-foreground/85">
              <span className={cn('h-2 w-2 rounded-full', TOPIC_COLORS[level].dot)} aria-hidden="true" />
              {TOPIC_COLORS[level].label}
            </span>
          ))}
        </div>

        <span className="font-mono text-[11px] text-muted-foreground tabular-nums">
          Max capacity {maxTotal.toLocaleString()} items/topic
        </span>
      </div>

      {/* Plot Area with Subtle Vertical Gridlines */}
      <div className="relative" role="img" aria-label="Question difficulty distribution by topic">
        <div className="pointer-events-none absolute inset-y-0 left-[72px] right-[52px]">
          {gridTicks.map((frac) => (
            <div
              key={frac}
              style={{ left: `${frac * 100}%` }}
              className="absolute inset-y-0 border-l border-dashed border-border/60"
            />
          ))}
        </div>

        <div className="relative space-y-2.5 py-1">
          {data.map((t, idx) => {
            const ePct = (t.easy / maxTotal) * 100;
            const mPct = (t.medium / maxTotal) * 100;
            const hPct = (t.hard / maxTotal) * 100;
            const isHovered = hoveredIdx === idx;
            const dimmed = hoveredIdx !== null && !isHovered;

            return (
              <div
                key={t.code}
                tabIndex={0}
                onMouseEnter={() => setHoveredIdx(idx)}
                onMouseLeave={() => setHoveredIdx(null)}
                onFocus={() => setHoveredIdx(idx)}
                onBlur={() => setHoveredIdx(null)}
                className={cn(
                  'relative grid grid-cols-[60px_1fr_40px] items-center gap-3 rounded-md px-1 py-1 text-xs transition-opacity duration-150 focus-visible:outline-2 focus-visible:outline-ring',
                  isHovered && 'bg-muted/70',
                  dimmed && 'opacity-55',
                )}
              >
                <span
                  className="truncate font-mono text-[11px] font-medium text-foreground"
                  title={t.name}
                >
                  {t.code}
                </span>

                <div className="relative flex h-2.5 w-full overflow-hidden rounded-full bg-muted">
                  <motion.div
                    initial={reducedMotion ? false : { scaleX: 0 }}
                    animate={{ scaleX: 1 }}
                    transition={
                      reducedMotion
                        ? { duration: 0 }
                        : { duration: 0.48, delay: idx * 0.025, ease: CHART_EASE }
                    }
                    style={{ originX: 0 }}
                    className="flex h-full w-full gap-[1px]"
                  >
                    {ePct > 0 && (
                      <div
                        style={{ width: `${ePct}%` }}
                        className={cn('h-full first:rounded-l-full last:rounded-r-full', TOPIC_COLORS.easy.bar)}
                      />
                    )}
                    {mPct > 0 && (
                      <div
                        style={{ width: `${mPct}%` }}
                        className={cn('h-full first:rounded-l-full last:rounded-r-full', TOPIC_COLORS.medium.bar)}
                      />
                    )}
                    {hPct > 0 && (
                      <div
                        style={{ width: `${hPct}%` }}
                        className={cn('h-full first:rounded-l-full last:rounded-r-full', TOPIC_COLORS.hard.bar)}
                      />
                    )}
                  </motion.div>
                </div>

                <span className="text-right font-mono text-[11px] font-medium text-foreground tabular-nums">
                  {t.active_questions.toLocaleString()}
                </span>

                {/* Anchored Floating Tooltip */}
                {isHovered && hovered && (
                  <div
                    role="tooltip"
                    className={cn(
                      'pointer-events-none absolute left-[72px] z-30 w-64 rounded-lg border border-border bg-popover p-3 text-xs text-popover-foreground shadow-md',
                      idx < 2 ? 'top-full mt-1.5' : 'bottom-full mb-1.5',
                    )}
                  >
                    <div className="flex items-center justify-between gap-2 border-b border-border/70 pb-1.5">
                      <span className="font-mono font-semibold text-foreground">{hovered.code}</span>
                      <span className="truncate text-[11px] text-muted-foreground">{hovered.name}</span>
                    </div>
                    <div className="mt-2 space-y-1.5">
                      {(
                        [
                          ['easy', hovered.easy],
                          ['medium', hovered.medium],
                          ['hard', hovered.hard],
                        ] as const
                      ).map(([level, count]) => (
                        <div key={level} className="flex items-center justify-between gap-3">
                          <span className="inline-flex items-center gap-1.5 text-muted-foreground">
                            <span className={cn('h-2 w-2 rounded-full', TOPIC_COLORS[level].dot)} />
                            {TOPIC_COLORS[level].label}
                          </span>
                          <span className="font-mono font-medium text-foreground tabular-nums">
                            {count.toLocaleString()}{' '}
                            <span className="text-muted-foreground">
                              ({formatShare(count, hovered.active_questions)})
                            </span>
                          </span>
                        </div>
                      ))}
                    </div>
                    <div className="mt-2 flex items-center justify-between border-t border-border/70 pt-1.5 font-mono text-[11px]">
                      <span className="text-muted-foreground">Total Active</span>
                      <span className="font-semibold text-foreground tabular-nums">
                        {hovered.active_questions.toLocaleString()}
                      </span>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* Bottom Scale Reference */}
        <div className="relative ml-[72px] mr-[52px] mt-1.5 flex justify-between font-mono text-[10px] text-muted-foreground tabular-nums">
          {gridTicks.map((frac) => (
            <span key={frac}>{Math.round(maxTotal * frac).toLocaleString()}</span>
          ))}
        </div>
      </div>
    </div>
  );
}

function buildTopRoundedBarPath(x: number, y: number, w: number, h: number, r: number): string {
  const radius = Math.min(r, w / 2, h);
  if (h <= 0) return '';
  if (radius <= 0.5) {
    return `M ${x} ${y + h} L ${x} ${y} L ${x + w} ${y} L ${x + w} ${y + h} Z`;
  }
  return [
    `M ${x} ${y + h}`,
    `L ${x} ${y + radius}`,
    `Q ${x} ${y} ${x + radius} ${y}`,
    `L ${x + w - radius} ${y}`,
    `Q ${x + w} ${y} ${x + w} ${y + radius}`,
    `L ${x + w} ${y + h}`,
    'Z',
  ].join(' ');
}

export function HistogramChart({
  bins,
  xLabel,
  yLabel,
  tone,
  barColor,
  ariaLabel,
  emptyLabel = 'No distribution data available.',
}: {
  bins: HistogramBin[];
  xLabel: string;
  yLabel: string;
  tone?: HistogramTone;
  barColor?: string;
  ariaLabel: string;
  emptyLabel?: string;
}) {
  const [activeIdx, setActiveIdx] = useState<number | null>(null);
  const reducedMotion = useReducedMotion();
  const chartId = useId();

  const resolvedTone: HistogramTone =
    tone ??
    (barColor?.toLowerCase().includes('047857') || barColor?.toLowerCase().includes('0d9488')
      ? 'emerald'
      : barColor?.toLowerCase().includes('6d28d9') || barColor?.toLowerCase().includes('7c3aed')
        ? 'violet'
        : 'slate');

  const palette = HISTOGRAM_PALETTE[resolvedTone];
  const primaryFill = tone ? palette.fill : (barColor ?? palette.fill);
  const hoverFill = tone ? palette.hoverFill : (barColor ?? palette.hoverFill);

  const totalCount = useMemo(
    () => bins.reduce((acc, b) => acc + Math.max(0, b.count), 0),
    [bins],
  );

  if (bins.length === 0) {
    return (
      <div className="flex h-52 items-center justify-center rounded-lg border border-dashed border-border bg-muted/30 text-sm text-muted-foreground">
        {emptyLabel}
      </div>
    );
  }

  const maxCount = Math.max(...bins.map((b) => b.count), 1);
  const allZero = totalCount === 0;

  const width = 540;
  const height = 212;
  const padL = 44;
  const padR = 14;
  const padT = 16;
  const padB = 34;
  const innerW = width - padL - padR;
  const innerH = height - padT - padB;
  const baselineY = padT + innerH;
  const slotW = innerW / bins.length;
  const barW = Math.max(5, Math.min(30, slotW * 0.64));

  // Deduplicate Y-axis ticks cleanly when small integer maxima occur (e.g., maxCount = 1 or 2)
  const rawTicks = [0, 0.25, 0.5, 0.75, 1].map((frac) => ({
    frac,
    val: Math.round(maxCount * frac),
  }));
  const seenTicks = new Set<number>();
  const yTicks = rawTicks.filter((t) => {
    if (seenTicks.has(t.val)) return false;
    seenTicks.add(t.val);
    return true;
  });

  const activeBin = activeIdx !== null ? bins[activeIdx] ?? null : null;
  const activeLeftPct =
    activeIdx !== null ? ((padL + activeIdx * slotW + slotW / 2) / width) * 100 : 50;

  return (
    <div className="relative space-y-2">
      <div className="flex items-center justify-between text-[11px] text-muted-foreground">
        <span className="font-medium">{yLabel}</span>
        <span className="font-mono tabular-nums">
          {allZero
            ? 'All recorded bins = 0'
            : `${bins.length} bins · Peak ${maxCount.toLocaleString()}`}
        </span>
      </div>

      <div className="relative">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="h-52 w-full overflow-visible"
          role="img"
          aria-label={ariaLabel}
          id={chartId}
        >
          {/* Horizontal Dashed Gridlines & Y Ticks */}
          {yTicks.map((tick) => {
            const y = padT + innerH * (1 - tick.frac);
            const isBaseline = tick.frac === 0;
            return (
              <g key={tick.frac}>
                <line
                  x1={padL}
                  y1={y}
                  x2={width - padR}
                  y2={y}
                  stroke="var(--border)"
                  strokeWidth={isBaseline ? 1.25 : 1}
                  strokeDasharray={isBaseline ? undefined : '3 3'}
                />
                <text
                  x={padL - 8}
                  y={y + 3.5}
                  textAnchor="end"
                  className="fill-muted-foreground font-mono text-[10px] tabular-nums"
                >
                  {tick.val >= 1000 ? `${(tick.val / 1000).toFixed(1)}k` : tick.val}
                </text>
              </g>
            );
          })}

          {/* Subtle Vertical Hover Guide */}
          {activeIdx !== null && (
            <line
              x1={padL + activeIdx * slotW + slotW / 2}
              y1={padT}
              x2={padL + activeIdx * slotW + slotW / 2}
              y2={baselineY}
              stroke="var(--border)"
              strokeDasharray="2 2"
            />
          )}

          {/* Bars + Quiet Zero-Bin Baseline Indicators + Full-Column Hit Targets */}
          {bins.map((bin, idx) => {
            const centerX = padL + idx * slotW + slotW / 2;
            const barX = centerX - barW / 2;
            const isZero = bin.count <= 0;
            const barH = isZero ? 0 : Math.max(3, (bin.count / maxCount) * innerH);
            const barY = baselineY - barH;
            const isSelected = activeIdx === idx;
            const dimmed = activeIdx !== null && !isSelected;
            const showLabel = bins.length <= 14 || idx % Math.ceil(bins.length / 10) === 0;

            return (
              <g
                key={`${bin.label}-${idx}`}
                tabIndex={0}
                onMouseEnter={() => setActiveIdx(idx)}
                onMouseLeave={() => setActiveIdx(null)}
                onFocus={() => setActiveIdx(idx)}
                onBlur={() => setActiveIdx(null)}
                className="cursor-pointer focus:outline-none"
              >
                {/* Invisible full-height hover column for smooth interaction even on 0-count or short bars */}
                <rect
                  x={padL + idx * slotW}
                  y={padT}
                  width={slotW}
                  height={innerH}
                  fill="transparent"
                />

                {isZero ? (
                  <rect
                    x={barX}
                    y={baselineY - 2}
                    width={barW}
                    height={2}
                    rx={1}
                    fill="var(--border)"
                    opacity={isSelected ? 1 : 0.75}
                  />
                ) : (
                  <motion.path
                    d={buildTopRoundedBarPath(barX, barY, barW, barH, 3.5)}
                    fill={isSelected ? hoverFill : primaryFill}
                    initial={reducedMotion ? false : { scaleY: 0, opacity: 0.7 }}
                    animate={{
                      scaleY: 1,
                      opacity: dimmed ? 0.38 : isSelected ? 1 : 0.9,
                    }}
                    transition={
                      reducedMotion
                        ? { duration: 0 }
                        : { duration: 0.42, delay: Math.min(idx * 0.018, 0.28), ease: CHART_EASE }
                    }
                    style={{
                      transformOrigin: `${centerX}px ${baselineY}px`,
                    }}
                  />
                )}

                {showLabel && (
                  <text
                    x={centerX}
                    y={height - 10}
                    textAnchor="middle"
                    className={cn(
                      'font-mono text-[10px] tabular-nums transition-colors',
                      isSelected ? 'fill-foreground font-semibold' : 'fill-muted-foreground',
                    )}
                  >
                    {bin.label}
                  </text>
                )}
              </g>
            );
          })}

          {/* X-axis caption */}
          <text
            x={padL + innerW / 2}
            y={height}
            textAnchor="middle"
            className="fill-muted-foreground text-[10px]"
          >
            {xLabel}
          </text>
        </svg>

        {/* Quiet Edge-Clamped Floating Tooltip */}
        {activeBin && (
          <div
            role="tooltip"
            style={{
              left: `${Math.min(82, Math.max(18, activeLeftPct))}%`,
            }}
            className="pointer-events-none absolute top-2 z-30 -translate-x-1/2 rounded-lg border border-border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-md"
          >
            <div className="flex items-center gap-2 whitespace-nowrap">
              <span
                className={cn('h-2 w-2 rounded-full', palette.swatchClass)}
                aria-hidden="true"
              />
              <span className="font-mono font-medium text-muted-foreground">
                {xLabel}: <strong className="text-foreground">{activeBin.label}</strong>
              </span>
            </div>
            <div className="mt-1 flex items-baseline justify-between gap-3 whitespace-nowrap font-mono">
              <span className="font-semibold text-foreground tabular-nums">
                {activeBin.count.toLocaleString()} {yLabel.toLowerCase()}
              </span>
              {totalCount > 0 && (
                <span className="text-[11px] text-muted-foreground tabular-nums">
                  {((activeBin.count / totalCount) * 100).toFixed(1)}%
                </span>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
