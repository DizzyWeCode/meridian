'use client';

/**
 * 7-day activity sparkline. Series is derived from real audit-log events
 * (`GET /v1/audit`) bucketed per day — it is explicitly labelled "activity
 * events / day", never passed off as a claims or throughput metric the API
 * does not report.
 */

import * as React from 'react';
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

export interface DayBucket {
  day: string; // ISO date (yyyy-mm-dd)
  label: string; // display label
  count: number;
}

/** Bucket arbitrary audit rows into the last `days` calendar days (UTC). */
export function bucketAuditByDay(
  rows: Array<{ created_at?: string | null }>,
  days = 7,
): DayBucket[] {
  const today = new Date();
  const buckets: DayBucket[] = [];
  const index = new Map<string, number>();

  for (let i = days - 1; i >= 0; i -= 1) {
    const d = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate()));
    d.setUTCDate(d.getUTCDate() - i);
    const iso = d.toISOString().slice(0, 10);
    index.set(iso, buckets.length);
    buckets.push({
      day: iso,
      label: d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', timeZone: 'UTC' }),
      count: 0,
    });
  }

  for (const row of rows) {
    if (!row.created_at) continue;
    const iso = String(row.created_at).slice(0, 10);
    const at = index.get(iso);
    if (at !== undefined) buckets[at].count += 1;
  }

  return buckets;
}

interface Props {
  data: DayBucket[];
  emptyHint?: string;
}

export default function Sparkline({ data, emptyHint }: Props) {
  const total = data.reduce((sum, d) => sum + d.count, 0);

  if (total === 0) {
    return (
      <div className="flex h-[180px] flex-col items-center justify-center gap-2 rounded border border-dashed border-line px-6 text-center">
        <p className="text-[13px] text-ink-2">No audit activity in the last 7 days</p>
        <p className="max-w-sm text-[12px] text-ink-4">
          {emptyHint ??
            'Once the console records actions (observations, evidence, approvals), they appear here as activity events per day.'}
        </p>
      </div>
    );
  }

  return (
    <div className="h-[180px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
          <defs>
            <linearGradient id="activityFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#22d3ee" stopOpacity={0.35} />
              <stop offset="100%" stopColor="#22d3ee" stopOpacity={0.02} />
            </linearGradient>
          </defs>
          <XAxis
            dataKey="label"
            tick={{ fill: '#6b7280', fontSize: 11 }}
            tickLine={false}
            axisLine={{ stroke: '#1f2430' }}
          />
          <YAxis
            allowDecimals={false}
            tick={{ fill: '#6b7280', fontSize: 11 }}
            tickLine={false}
            axisLine={false}
            width={44}
          />
          <Tooltip
            cursor={{ stroke: '#f5a524', strokeDasharray: '3 3' }}
            contentStyle={{
              background: '#14171d',
              border: '1px solid #1f2430',
              borderRadius: 6,
              fontSize: 12,
              color: '#e5e7eb',
            }}
            labelStyle={{ color: '#9ca3af' }}
            formatter={(value) => [`${value} events`, 'activity']}
          />
          <Area
            type="monotone"
            dataKey="count"
            stroke="#22d3ee"
            strokeWidth={2}
            fill="url(#activityFill)"
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
