"use client"

import { queryChartData } from '@/controllers/API/dashboard'
import { ChartDataResponse, MetricDataResponse } from '@/pages/Dashboard/types/chartData'
import { ChartType, DashboardComponent } from '@/pages/Dashboard/types/dataConfig'
import { useEditorDashboardStore } from '@/store/dashboardStore'
import { useEffect, useState } from 'react'
import { useQuery } from 'react-query'
import { BaseChart } from './BaseChart'
import { MetricCard } from './MetricCard'
import { useTranslation } from 'react-i18next'
import { translateDashboardLabel } from '../../utils/translate'
import { ArrowLeft } from 'lucide-react'

interface ChartContainerProps {
  isDark: boolean;
  isPreviewMode: boolean;
  component: DashboardComponent;
  setSubTitle?: (val: string) => void;
}

export function ChartContainer({ isPreviewMode, isDark, component, setSubTitle }: ChartContainerProps) {
  const { t } = useTranslation("dashboard")

  const [selectedApiKeyId, setSelectedApiKeyId] = useState<string | undefined>(undefined)
  const [selectedApiKeyName, setSelectedApiKeyName] = useState<string | undefined>(undefined)

  const chartRefreshTriggers = useEditorDashboardStore(state => state.chartRefreshTriggers)
  const currentDashboard = useEditorDashboardStore(state => state.currentDashboard)
  const refreshInfo = chartRefreshTriggers[component.id]
  const refreshTrigger = refreshInfo?.trigger || 0
  const queryParams = refreshInfo?.queryParams || []
  const displayTitle = translateDashboardLabel(component.title, t)

  // 同步工作流名称路径到父组件 Wrapper 标题右侧
  useEffect(() => {
    if (component.dataset_code === 'builtin_api_key_invoke_stats') {
      setSubTitle?.(selectedApiKeyName ? `/ ${selectedApiKeyName}` : '')
    }
  }, [selectedApiKeyName, setSubTitle, component.dataset_code])

  useEffect(() => {
    return () => {
      setSubTitle?.('')
    }
  }, [setSubTitle])

  // Query chart data
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['chartData', component.id, refreshTrigger, selectedApiKeyId],
    queryFn: () => queryChartData({
      useId: isPreviewMode,
      dashboardId: currentDashboard?.id,
      component,
      queryParams,
      api_key_id: selectedApiKeyId
    }),
    enabled: false
  });

  // Refetch when refresh trigger or selectedApiKeyId changes
  useEffect(() => {
    if (refreshTrigger > 0) {
      console.log('refreshInfo :>> ', component, refreshInfo);
      refetch()
    }
  }, [refreshTrigger, selectedApiKeyId, refetch])

  const handleChartClick = (params: any) => {
    if (component.dataset_code === 'builtin_api_key_invoke_stats') {
      if (!selectedApiKeyId && params?.data?.api_key_id) {
        setSelectedApiKeyId(params.data.api_key_id)
        setSelectedApiKeyName(params.name || params.data.api_key_id)
      }
    }
  }

  const handleBack = () => {
    setSelectedApiKeyId(undefined)
    setSelectedApiKeyName(undefined)
  }

  // Loading state
  if (isLoading) {
    return (
      <div className="relative w-full h-full flex items-center justify-center overflow-hidden rounded-xl border border-[#f0f7ff] bg-[#f8fbff]">
        <div
          className="absolute inset-0 animate-shimmer"
          style={{
            background: 'linear-gradient(90deg, rgba(191, 219, 253, 0.01) 30%,  #fff 50%, rgba(191, 219, 253, 0.01) 70%)',
            backgroundSize: '200% 100%',
          }}
        />

        <div className="relative z-10 bg-white px-6 py-2 rounded-md backdrop-blur-sm">
          <div className="flex items-center gap-3">
            <span className="text-[#8da9ff] font-medium text-lg tracking-wider break-keep">
              {t('updatingCharts')}
            </span>
          </div>
        </div>

        <style>{`
        @keyframes shimmer {
          0% { background-position: 200% 0; }
          100% { background-position: -200% 0; }
        }
        .animate-shimmer {
          animation: shimmer 3s infinite linear;
        }
      `}</style>
      </div>
    );
  }

  // No data
  if (error || !component.data_config.isConfigured || !data) {
    return (
      <div className={`flex items-center justify-center h-full overflow-hidden relative ${component.type === ChartType.Metric && 'pt-4'}`}>
        {component.type === ChartType.Metric && <h3 className="absolute top-0 left-0 text-sm font-medium truncate dark:text-gray-400">
          <span className="no-drag cursor-pointer">{displayTitle}</span>
        </h3>}
        {selectedApiKeyId && (
          <div className="absolute top-[-30px] right-0 z-20 no-drag">
            <button
              onClick={handleBack}
              className="flex items-center gap-1 px-2 py-0.5 text-xs font-medium rounded-md border border-border bg-background/50 hover:bg-background/80 backdrop-blur-md transition-all duration-200 cursor-pointer pointer-events-auto"
            >
              <ArrowLeft className="h-3 w-3 mr-1" />
              <span>{t('back')}</span>
            </button>
          </div>
        )}
        <img src={`${__APP_ENV__.BASE_URL}/assets/dashboard/ept-${component.type}.png`} className="max-w-60 max-h-full" />
        <div className='flex size-full absolute justify-center items-center'>
          <span className="text-sm bg-gray-50/80 px-2 py-1 text-primary truncate">{t('noDataInChart')}</span>
        </div>
      </div>
    );
  }

  // Render metric card
  if (component.type === 'metric') {
    return <MetricCard
      title={displayTitle}
      data={data as MetricDataResponse}
      dataConfig={component.data_config}
      isPreviewMode={isPreviewMode}
      styleConfig={component.style_config} />;
  }

  // Render chart
  return (
    <div className="relative h-full">
      {selectedApiKeyId && (
        <div className="absolute top-[-30px] right-0 z-20 no-drag">
          <button
            onClick={handleBack}
            className="flex items-center gap-1 px-2 py-0.5 text-xs font-medium rounded-md border border-border bg-background/50 hover:bg-background/80 backdrop-blur-md transition-all duration-200 cursor-pointer pointer-events-auto"
          >
            <ArrowLeft className="h-3 w-3 mr-1" />
            <span>{t('back')}</span>
          </button>
        </div>
      )}
      <BaseChart
        isDark={isDark}
        data={data as ChartDataResponse}
        chartType={component.type}
        dataConfig={component.data_config}
        styleConfig={component.style_config}
        onChartClick={handleChartClick}
      />
    </div>
  );
}
