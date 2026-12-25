import type { CSSProperties } from 'react';

export interface ChartThemeTokens {
  isDark: boolean;
  surfaceBg: string;
  gridStroke: string;
  axisStroke: string;
  tickFill: string;
  seriesPrimary: string;
  seriesSecondary: string;
  seriesAccent: string;
  seriesComparison: string;
  cursorFill: string;
  legendTextColor: string;
  tooltipContentStyle: CSSProperties;
  tooltipLabelStyle: CSSProperties;
  tooltipItemStyle: CSSProperties;
}

/**
 * Shared theme-aware color tokens for Recharts and interactive charts.
 * Aligned strictly with index.css --rs-* CSS variables for Dark and Light themes.
 */
export function getChartTheme(isDark: boolean): ChartThemeTokens {
  if (isDark) {
    return {
      isDark: true,
      surfaceBg: '#111C2A',
      gridStroke: '#263448',
      axisStroke: '#384B66',
      tickFill: '#CBD5E1',
      seriesPrimary: '#8B7CF6',
      seriesSecondary: '#F97316',
      seriesAccent: '#14B8A6',
      seriesComparison: '#475569',
      cursorFill: 'rgba(139, 124, 246, 0.14)',
      legendTextColor: '#E2E8F0',
      tooltipContentStyle: {
        backgroundColor: '#0F172A',
        border: '1px solid #384B66',
        borderRadius: '8px',
        color: '#F1F5F9',
        boxShadow: '0 10px 25px -5px rgba(0, 0, 0, 0.55)',
        fontSize: '12px',
        padding: '8px 12px',
      },
      tooltipLabelStyle: {
        color: '#E2E8F0',
        fontWeight: 600,
        marginBottom: '4px',
      },
      tooltipItemStyle: {
        color: '#F1F5F9',
        padding: '1px 0',
      },
    };
  }

  return {
    isDark: false,
    surfaceBg: '#FFFFFF',
    gridStroke: '#E2E8F0',
    axisStroke: '#CBD5E1',
    tickFill: '#334155',
    seriesPrimary: '#6366F1',
    seriesSecondary: '#EA580C',
    seriesAccent: '#0D9488',
    seriesComparison: '#94A3B8',
    cursorFill: 'rgba(99, 102, 241, 0.10)',
    legendTextColor: '#1E293B',
    tooltipContentStyle: {
      backgroundColor: '#FFFFFF',
      border: '1px solid #CBD5E1',
      borderRadius: '8px',
      color: '#0F172A',
      boxShadow: '0 10px 25px -5px rgba(15, 23, 42, 0.14)',
      fontSize: '12px',
      padding: '8px 12px',
    },
    tooltipLabelStyle: {
      color: '#0F172A',
      fontWeight: 600,
      marginBottom: '4px',
    },
    tooltipItemStyle: {
      color: '#1E293B',
      padding: '1px 0',
    },
  };
}
