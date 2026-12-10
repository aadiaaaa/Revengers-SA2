import { useState } from 'react';

interface TopicBarDatum {
  code: string;
  name: string;
  easy: number;
  medium: number;
  hard: number;
  active_questions: number;
}

export function TopicDistributionChart({ data }: { data: TopicBarDatum[] }) {
  const [hovered, setHovered] = useState<TopicBarDatum | null>(null);
  if (data.length === 0) {
    return (
      <div className="flex h-56 items-center justify-center text-sm text-slate-500">
        No active topic distribution data yet.
      </div>
    );
  }

  const maxTotal = Math.max(...data.map((d) => d.active_questions), 1);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
        <div className="flex items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-emerald-600" />
            Easy
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-blue-600" />
            Medium
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-slate-700" />
            Hard
          </span>
        </div>
        {hovered ? (
          <span className="font-mono text-slate-800 tabular-nums">
            {hovered.code} ({hovered.name}): {hovered.easy}E / {hovered.medium}M / {hovered.hard}H ={' '}
            {hovered.active_questions}
          </span>
        ) : (
          <span className="text-slate-400">Hover any row for exact breakdown</span>
        )}
      </div>

      <div className="space-y-2" role="img" aria-label="Question difficulty distribution by topic">
        {data.map((t) => {
          const ePct = (t.easy / maxTotal) * 100;
          const mPct = (t.medium / maxTotal) * 100;
          const hPct = (t.hard / maxTotal) * 100;
          return (
            <div
              key={t.code}
              tabIndex={0}
              onMouseEnter={() => setHovered(t)}
              onMouseLeave={() => setHovered(null)}
              onFocus={() => setHovered(t)}
              className="group grid grid-cols-[64px_1fr_52px] items-center gap-3 rounded px-1 py-0.5 text-xs focus-visible:outline-2 focus-visible:outline-blue-600"
            >
              <span className="font-mono font-medium text-slate-700">{t.code}</span>
              <div className="flex h-5 w-full overflow-hidden rounded-xs bg-slate-100">
                <div
                  style={{ width: `${ePct}%` }}
                  className="bg-emerald-600 transition-opacity group-hover:opacity-90"
                  title={`${t.code} Easy: ${t.easy}`}
                />
                <div
                  style={{ width: `${mPct}%` }}
                  className="bg-blue-600 transition-opacity group-hover:opacity-90"
                  title={`${t.code} Medium: ${t.medium}`}
                />
                <div
                  style={{ width: `${hPct}%` }}
                  className="bg-slate-700 transition-opacity group-hover:opacity-90"
                  title={`${t.code} Hard: ${t.hard}`}
                />
              </div>
              <span className="text-right font-mono text-slate-700 tabular-nums">
                {t.active_questions}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

interface HistogramBin {
  label: string;
  count: number;
}

export function HistogramChart({
  bins,
  xLabel,
  yLabel,
  barColor = '#1D4ED8',
  ariaLabel,
}: {
  bins: HistogramBin[];
  xLabel: string;
  yLabel: string;
  barColor?: string;
  ariaLabel: string;
}) {
  const [activeIdx, setActiveIdx] = useState<number | null>(null);

  if (bins.length === 0) {
    return (
      <div className="flex h-44 items-center justify-center text-sm text-slate-500">
        No distribution data available.
      </div>
    );
  }

  const maxCount = Math.max(...bins.map((b) => b.count), 1);
  const width = 520;
  const height = 180;
  const padL = 44;
  const padR = 14;
  const padT = 14;
  const padB = 30;
  const innerW = width - padL - padR;
  const innerH = height - padT - padB;
  const slotW = innerW / bins.length;
  const barW = Math.max(4, Math.min(34, slotW * 0.72));

  const activeBin = activeIdx !== null ? bins[activeIdx] : null;

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-xs text-slate-500">
        <span>{yLabel}</span>
        {activeBin ? (
          <span className="font-mono font-medium text-slate-900 tabular-nums">
            {xLabel} = {activeBin.label}: {activeBin.count.toLocaleString()}
          </span>
        ) : (
          <span>Hover or focus bars for exact counts</span>
        )}
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-44 w-full overflow-visible"
        role="img"
        aria-label={ariaLabel}
      >
        {[0, 0.5, 1].map((frac) => {
          const y = padT + innerH * (1 - frac);
          const tickVal = Math.round(maxCount * frac);
          return (
            <g key={frac}>
              <line
                x1={padL}
                y1={y}
                x2={width - padR}
                y2={y}
                stroke="#E2E8F0"
                strokeDasharray={frac === 0 ? undefined : '3 3'}
              />
              <text
                x={padL - 6}
                y={y + 3}
                textAnchor="end"
                className="fill-slate-400 font-mono text-[10px]"
              >
                {tickVal >= 1000 ? `${(tickVal / 1000).toFixed(1)}k` : tickVal}
              </text>
            </g>
          );
        })}

        {bins.map((bin, idx) => {
          const barH = (bin.count / maxCount) * innerH;
          const x = padL + idx * slotW + (slotW - barW) / 2;
          const y = padT + innerH - barH;
          const isSelected = activeIdx === idx;
          const showLabel = bins.length <= 16 || idx % Math.ceil(bins.length / 12) === 0;
          return (
            <g key={bin.label}>
              <rect
                x={x}
                y={y}
                width={barW}
                height={Math.max(barH, 1.5)}
                rx={2}
                fill={barColor}
                opacity={activeIdx === null || isSelected ? 0.92 : 0.45}
                tabIndex={0}
                onMouseEnter={() => setActiveIdx(idx)}
                onMouseLeave={() => setActiveIdx(null)}
                onFocus={() => setActiveIdx(idx)}
                onBlur={() => setActiveIdx(null)}
                className="cursor-pointer transition-opacity focus:outline-none"
              />
              {showLabel && (
                <text
                  x={x + barW / 2}
                  y={height - 10}
                  textAnchor="middle"
                  className="fill-slate-500 font-mono text-[10px]"
                >
                  {bin.label}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
