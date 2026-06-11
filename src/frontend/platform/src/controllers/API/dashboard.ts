// Mock API functions for dashboard operations

import { generateUUID } from "@/components/bs-ui/utils";
import { getDefaultMetricStyle } from "@/pages/Dashboard/colorSchemes";
import { ChartType, Dashboard, DashboardComponent, DataConfig, LayoutItem, QueryConfig, TimeRangeMode, TimeRangeType } from "@/pages/Dashboard/types/dataConfig";
import { QueryDataResponse } from '@/pages/Dashboard/types/chartData';
import { cloneDeep } from "lodash-es";
import { getApiDashboardStatsApi, getApiKeyInvokeStatsApi } from "./apiKey";
import axios from "../request";

// Simulate API delay
const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

const API_STATS_DATASET_CODE = 'builtin_api_stats'
const API_INVOKE_TREND_DATASET_CODE = 'builtin_api_invoke_trend'
const API_TOTAL_METRIC_DATASET_CODE = 'builtin_api_total_metric'
const API_INVOKE_TOTAL_METRIC_DATASET_CODE = 'builtin_api_invoke_total_metric'
const API_KEY_INVOKE_STATS_DATASET_CODE = 'builtin_api_key_invoke_stats'

const API_STATS_COMPONENT_ID = 'builtin_api_data'
const API_INVOKE_TREND_COMPONENT_ID = 'builtin_api_invoke_trend'
const API_TOTAL_METRIC_COMPONENT_ID = 'builtin_api_total_metric'
const API_INVOKE_TOTAL_METRIC_COMPONENT_ID = 'builtin_api_invoke_total_metric'
const API_KEY_INVOKE_STATS_COMPONENT_ID = 'builtin_api_key_invoke_stats'

function createNumberFormat(suffix = '') {
    return {
        type: 'number' as const,
        decimalPlaces: 0,
        suffix,
        thousandSeparator: true
    }
}

function createDimensionField(fieldId: string, fieldName: string, fieldCode: string) {
    return {
        fieldId,
        fieldName,
        fieldCode,
        displayName: fieldName,
        sort: null,
        timeGranularity: null
    }
}

function createMetricField(fieldId: string, fieldName: string, fieldCode: string, suffix = '') {
    return {
        fieldId,
        fieldName,
        fieldCode,
        displayName: fieldName,
        aggregation: 'count',
        isVirtual: false,
        sort: null,
        numberFormat: createNumberFormat(suffix)
    }
}

function createBuiltinDataConfig(dimensionName: string, metricName: string, suffix = ''): DataConfig {
    const dimension = createDimensionField(`${dimensionName}_dimension`, dimensionName, dimensionName)
    const metric = createMetricField(`${metricName}_metric`, metricName, metricName, suffix)

    return {
        dimensions: [dimension],
        metrics: [metric],
        fieldOrder: [
            { fieldId: dimension.fieldId, fieldType: 'dimension' },
            { fieldId: metric.fieldId, fieldType: 'metric' }
        ],
        filters: [],
        resultLimit: { limitType: 'all' },
        isConfigured: true
    }
}

function createBuiltinChartStyle() {
    return {
        ...getDefaultMetricStyle('', ''),
        showDataLabel: false,
        titleFontSize: 16,
        legendPosition: 'top',
        legendFontSize: 12,
        xAxisFontSize: 12,
        yAxisFontSize: 12,
        showLegend: false,
        showAxis: true,
        showGrid: false,
    }
}

function createBuiltinMetricStyle(title: string) {
    return {
        ...getDefaultMetricStyle(title, ''),
        title,
        titleFontSize: 16,
        titleBold: true,
        metricFontSize: 28,
        metricColor: '#4882f6',
        metricAlign: 'left',
        metricBold: true,
        showSubtitle: false,
    }
}

function createBuiltinMetricDataConfig(metricName: string): DataConfig {
    const metric = createMetricField(`${metricName}_metric`, metricName, metricName)

    return {
        dimensions: [],
        metrics: [metric],
        fieldOrder: [
            { fieldId: metric.fieldId, fieldType: 'metric' }
        ],
        filters: [],
        resultLimit: { limitType: 'all' },
        isConfigured: true
    }
}

function createApiStatsComponent(dashboardId: string): DashboardComponent {
    return {
        id: API_STATS_COMPONENT_ID,
        dashboard_id: dashboardId,
        title: 'API 数据',
        type: ChartType.Bar,
        dataset_code: API_STATS_DATASET_CODE,
        data_config: createBuiltinDataConfig('API类型', 'API数量'),
        style_config: createBuiltinChartStyle(),
        create_time: '',
        update_time: ''
    }
}

function createApiInvokeTrendComponent(dashboardId: string): DashboardComponent {
    return {
        id: API_INVOKE_TREND_COMPONENT_ID,
        dashboard_id: dashboardId,
        title: 'API 调用数据',
        type: ChartType.Area,
        dataset_code: API_INVOKE_TREND_DATASET_CODE,
        data_config: createBuiltinDataConfig('时间', 'API调用次数'),
        style_config: createBuiltinChartStyle(),
        create_time: '',
        update_time: ''
    }
}

function createApiTotalMetricComponent(dashboardId: string): DashboardComponent {
    return {
        id: API_TOTAL_METRIC_COMPONENT_ID,
        dashboard_id: dashboardId,
        title: 'API数',
        type: ChartType.Metric,
        dataset_code: API_TOTAL_METRIC_DATASET_CODE,
        data_config: createBuiltinMetricDataConfig('API数'),
        style_config: createBuiltinMetricStyle('API数'),
        create_time: '',
        update_time: ''
    }
}

function createApiInvokeTotalMetricComponent(dashboardId: string): DashboardComponent {
    return {
        id: API_INVOKE_TOTAL_METRIC_COMPONENT_ID,
        dashboard_id: dashboardId,
        title: 'API调用次数',
        type: ChartType.Metric,
        dataset_code: API_INVOKE_TOTAL_METRIC_DATASET_CODE,
        data_config: createBuiltinMetricDataConfig('API调用次数'),
        style_config: createBuiltinMetricStyle('API调用次数'),
        create_time: '',
        update_time: ''
    }
}

function createApiKeyInvokeStatsComponent(dashboardId: string): DashboardComponent {
    return {
        id: API_KEY_INVOKE_STATS_COMPONENT_ID,
        dashboard_id: dashboardId,
        title: 'API调用统计',
        type: ChartType.Bar,
        dataset_code: API_KEY_INVOKE_STATS_DATASET_CODE,
        data_config: createBuiltinDataConfig('API Key', '调用次数'),
        style_config: createBuiltinChartStyle(),
        create_time: '',
        update_time: ''
    }
}

function isApiKeyInvokeStatsComponent(component: DashboardComponent) {
    return component.id === API_KEY_INVOKE_STATS_COMPONENT_ID || component.dataset_code === API_KEY_INVOKE_STATS_DATASET_CODE
}

function normalizeApiKeyInvokeStatsComponent(component: DashboardComponent, dashboardId: string): DashboardComponent {
    return {
        ...component,
        id: API_KEY_INVOKE_STATS_COMPONENT_ID,
        dashboard_id: dashboardId,
        title: 'API调用统计',
        type: ChartType.Bar,
        dataset_code: API_KEY_INVOKE_STATS_DATASET_CODE,
        data_config: createBuiltinDataConfig('API Key', '调用次数'),
        style_config: {
            ...(component.style_config || {}),
            ...createBuiltinChartStyle()
        }
    }
}

function isApiStatsComponent(component: DashboardComponent) {
    return component.id === API_STATS_COMPONENT_ID || component.dataset_code === API_STATS_DATASET_CODE
}

function isApiInvokeTrendComponent(component: DashboardComponent) {
    return component.id === API_INVOKE_TREND_COMPONENT_ID || component.dataset_code === API_INVOKE_TREND_DATASET_CODE
}

function isApiTotalMetricComponent(component: DashboardComponent) {
    return component.id === API_TOTAL_METRIC_COMPONENT_ID || component.dataset_code === API_TOTAL_METRIC_DATASET_CODE
}

function isApiInvokeTotalMetricComponent(component: DashboardComponent) {
    return component.id === API_INVOKE_TOTAL_METRIC_COMPONENT_ID || component.dataset_code === API_INVOKE_TOTAL_METRIC_DATASET_CODE
}

function normalizeApiStatsComponent(component: DashboardComponent, dashboardId: string): DashboardComponent {
    return {
        ...component,
        id: API_STATS_COMPONENT_ID,
        dashboard_id: dashboardId,
        title: 'API 数据',
        type: ChartType.Bar,
        dataset_code: API_STATS_DATASET_CODE,
        data_config: createBuiltinDataConfig('API类型', 'API数量'),
        style_config: {
            ...(component.style_config || {}),
            ...createBuiltinChartStyle()
        }
    }
}

function normalizeApiInvokeTrendComponent(component: DashboardComponent, dashboardId: string): DashboardComponent {
    return {
        ...component,
        id: API_INVOKE_TREND_COMPONENT_ID,
        dashboard_id: dashboardId,
        title: 'API 调用数据',
        type: ChartType.Area,
        dataset_code: API_INVOKE_TREND_DATASET_CODE,
        data_config: createBuiltinDataConfig('时间', 'API调用次数'),
        style_config: {
            ...(component.style_config || {}),
            ...createBuiltinChartStyle()
        }
    }
}

function normalizeApiTotalMetricComponent(component: DashboardComponent, dashboardId: string): DashboardComponent {
    return {
        ...component,
        id: API_TOTAL_METRIC_COMPONENT_ID,
        dashboard_id: dashboardId,
        title: 'API数',
        type: ChartType.Metric,
        dataset_code: API_TOTAL_METRIC_DATASET_CODE,
        data_config: createBuiltinMetricDataConfig('API数'),
        style_config: {
            ...(component.style_config || {}),
            ...createBuiltinMetricStyle('API数')
        }
    }
}

function normalizeApiInvokeTotalMetricComponent(component: DashboardComponent, dashboardId: string): DashboardComponent {
    return {
        ...component,
        id: API_INVOKE_TOTAL_METRIC_COMPONENT_ID,
        dashboard_id: dashboardId,
        title: 'API调用次数',
        type: ChartType.Metric,
        dataset_code: API_INVOKE_TOTAL_METRIC_DATASET_CODE,
        data_config: createBuiltinMetricDataConfig('API调用次数'),
        style_config: {
            ...(component.style_config || {}),
            ...createBuiltinMetricStyle('API调用次数')
        }
    }
}

function ensureLayout(layouts: LayoutItem[], componentId: string, x: number, y: number): LayoutItem[] {
    if (layouts.some(layout => layout.i === componentId)) return layouts

    return [
        ...layouts,
        {
            i: componentId,
            x,
            y,
            w: 12,
            h: 8,
            minW: 6,
            minH: 5,
            maxW: 24,
            maxH: 24
        }
    ]
}

function ensureLayoutWithDim(layouts: LayoutItem[], componentId: string, x: number, y: number, w: number, h: number): LayoutItem[] {
    if (layouts.some(layout => layout.i === componentId)) return layouts

    return [
        ...layouts,
        {
            i: componentId,
            x,
            y,
            w,
            h,
            minW: 6,
            minH: 5,
            maxW: 24,
            maxH: 24
        }
    ]
}

function ensureMetricRowLayouts(layouts: LayoutItem[], components: DashboardComponent[]): LayoutItem[] {
    const componentMap = new Map(components.map(component => [component.id, component]))
    const metricLayouts = layouts.filter(layout => componentMap.get(layout.i)?.type === ChartType.Metric)
    const topMetricY = metricLayouts.length ? Math.min(...metricLayouts.map(layout => layout.y)) : 0
    const existingTopMetricLayouts = metricLayouts
        .filter(layout => layout.y === topMetricY)
        .filter(layout => ![API_TOTAL_METRIC_COMPONENT_ID, API_INVOKE_TOTAL_METRIC_COMPONENT_ID].includes(layout.i))
        .sort((a, b) => a.x - b.x)
    const rowIds = [
        ...existingTopMetricLayouts.map(layout => layout.i),
        API_TOTAL_METRIC_COMPONENT_ID,
        API_INVOKE_TOTAL_METRIC_COMPONENT_ID
    ].filter((id, index, ids) => ids.indexOf(id) === index)
    const widths = [3, 3, 4, 4, 4, 3, 3]
    let nextX = 0
    const rowLayoutMap = new Map(rowIds.map((id, index) => {
        const width = widths[index] || 3
        const layout = {
            i: id,
            x: nextX,
            y: topMetricY,
            w: width,
            h: 3,
            minW: 2,
            minH: 2,
            maxW: 24,
            maxH: 24
        }
        nextX += width
        return [id, layout]
    }))
    const nextLayouts = layouts
        .filter(layout => !rowLayoutMap.has(layout.i))
        .map(layout => ({ ...layout }))

    return [
        ...nextLayouts,
        ...rowIds.map(id => rowLayoutMap.get(id))
    ]
}

function appendBuiltinApiDashboardComponents(dashboard: Dashboard): Dashboard {
    if (!dashboard?.is_default && dashboard?.title !== '统计看板') return dashboard

    const nextDashboard = cloneDeep(dashboard)
    const components = nextDashboard.components || []
    const normalizedComponents = components.map(component => {
        if (isApiStatsComponent(component)) {
            return normalizeApiStatsComponent(component, nextDashboard.id)
        }
        if (isApiInvokeTrendComponent(component)) {
            return normalizeApiInvokeTrendComponent(component, nextDashboard.id)
        }
        if (isApiTotalMetricComponent(component)) {
            return normalizeApiTotalMetricComponent(component, nextDashboard.id)
        }
        if (isApiInvokeTotalMetricComponent(component)) {
            return normalizeApiInvokeTotalMetricComponent(component, nextDashboard.id)
        }
        if (isApiKeyInvokeStatsComponent(component)) {
            return normalizeApiKeyInvokeStatsComponent(component, nextDashboard.id)
        }
        return component
    })
    const layouts = nextDashboard.layout_config?.layouts || []
    const hasApiStats = normalizedComponents.some(isApiStatsComponent)
    const hasApiInvokeTrend = normalizedComponents.some(isApiInvokeTrendComponent)
    const hasApiTotalMetric = normalizedComponents.some(isApiTotalMetricComponent)
    const hasApiInvokeTotalMetric = normalizedComponents.some(isApiInvokeTotalMetricComponent)
    const hasApiKeyInvokeStats = normalizedComponents.some(isApiKeyInvokeStatsComponent)

    const nextComponents = [
        ...normalizedComponents,
        ...(!hasApiTotalMetric ? [createApiTotalMetricComponent(nextDashboard.id)] : []),
        ...(!hasApiInvokeTotalMetric ? [createApiInvokeTotalMetricComponent(nextDashboard.id)] : []),
        ...(!hasApiStats ? [createApiStatsComponent(nextDashboard.id)] : []),
        ...(!hasApiInvokeTrend ? [createApiInvokeTrendComponent(nextDashboard.id)] : []),
        ...(!hasApiKeyInvokeStats ? [createApiKeyInvokeStatsComponent(nextDashboard.id)] : [])
    ]
    const bottomY = layouts.length > 0 ? Math.max(...layouts.map(layout => layout.y + layout.h)) : 0
    let nextLayouts = ensureMetricRowLayouts(layouts, nextComponents)
    nextLayouts = ensureLayout(nextLayouts, API_STATS_COMPONENT_ID, 0, bottomY)
    nextLayouts = ensureLayout(nextLayouts, API_INVOKE_TREND_COMPONENT_ID, 12, bottomY)
    nextLayouts = ensureLayoutWithDim(nextLayouts, API_KEY_INVOKE_STATS_COMPONENT_ID, 0, bottomY + 8, 24, 10)

    nextDashboard.components = nextComponents.map(component => {
        if (component.type !== ChartType.Query) return component

        const dataConfig = component.data_config as QueryConfig
        const linkedComponentIds = dataConfig.linkedComponentIds || []
        return {
            ...component,
            data_config: {
                ...dataConfig,
                linkedComponentIds: Array.from(new Set([
                    ...linkedComponentIds,
                    API_TOTAL_METRIC_COMPONENT_ID,
                    API_INVOKE_TOTAL_METRIC_COMPONENT_ID,
                    API_STATS_COMPONENT_ID,
                    API_INVOKE_TREND_COMPONENT_ID,
                    API_KEY_INVOKE_STATS_COMPONENT_ID
                ]))
            }
        }
    })
    nextDashboard.layout_config = {
        ...nextDashboard.layout_config,
        layouts: nextLayouts
    }

    return nextDashboard
}

export async function getDashboards(): Promise<Dashboard[]> {
    // has administrative privileges or can view published dashboards
    return await axios.get(`/api/v1/telemetry/dashboard`).then(res =>
        res.data.filter(dashboard => (dashboard.write || dashboard.status === 'published')));
}

export async function getDashboard(id: string, fromShare: boolean = false): Promise<Dashboard> {
    const query = fromShare ? `?from_share=true` : ''
    return await axios.get(`/api/v1/telemetry/dashboard/${id}${query}`).then(appendBuiltinApiDashboardComponents);
}

export async function createDashboard(title: string): Promise<Dashboard> {
    return await axios.post(`/api/v1/telemetry/dashboard`, {
        title,
        description: "",
        layout_config: { layouts: [] },
        style_config: { theme: 'light' }
    })
}

export async function updateDashboardTitle(id: string, title: string): Promise<Dashboard> {
    return await axios.post(`/api/v1/telemetry/dashboard/${id}/title`, {
        title
    })
}

export async function setDefaultDashboard(id: string): Promise<Dashboard> {
    return await axios.post(`/api/v1/telemetry/dashboard/${id}/default`, {
        dashboard_id: id
    })
}

export async function copyDashboard({ id, title }: { id: string, title: string }): Promise<Dashboard> {
    return await axios.post(`/api/v1/telemetry/dashboard/${id}/copy`, {
        new_title: title
    })
}

export async function updateDashboard(id: string, data: Partial<Dashboard>): Promise<Dashboard> {
    const payload = cloneDeep(data);
    // delete time
    delete payload.create_time;
    delete payload.update_time;
    payload.components.forEach(component => {
        delete component.create_time;
        delete component.update_time;
    })
    return await axios.put(`/api/v1/telemetry/dashboard/${id}`, payload)
}

export async function deleteDashboard(id: string): Promise<void> {
    return await axios.delete(`/api/v1/telemetry/dashboard/${id}`)
}


export async function getShareLink(id: string): Promise<string> {
    await delay(300)
    return `${window.location.origin}/share/${id}`
}

export async function publishDashboard(id: string, status: any): Promise<Dashboard> {
    return await axios.post(`/api/v1/telemetry/dashboard/${id}/status`, {
        status
    })
}

export async function copyComponentTo(component: DashboardComponent, targetId: string, layout: LayoutItem): Promise<any> {
    const targetDashboard = await getDashboard(targetId)
    console.log('targetDashboard :>> ', targetDashboard, layout);
    const copyComponentId = generateUUID(6)
    targetDashboard.components.push({
        ...component,
        id: copyComponentId
    })

    // // Calculate position at bottom left of target dashboard
    const maxY = targetDashboard.layout_config.layouts.length > 0
        ? Math.max(...targetDashboard.layout_config.layouts.map(l => l.y + l.h))
        : 0
    const newLayoutItem: LayoutItem = {
        ...layout,
        i: copyComponentId,
        x: 0,
        y: maxY
    }

    targetDashboard.layout_config.layouts.push(newLayoutItem)
    return await updateDashboard(targetId, targetDashboard)
}

// Dataset related types and APIs
// 时间粒度
export interface TimeGranularity {
    name: string
    aggregation: Record<string, any>
}

// 维度配置
export interface DimensionConfig {
    name: string
    type: 'integer' | 'keyword' | 'date'
    field: string
    time_granularity?: TimeGranularity[]
    aggregation?: Record<string, any>
    aggregation_name: string
    bucket_path: string
}

// 指标配置
export interface MetricConfig {
    name: string
    filter?: Record<string, any>
    aggregation: Record<string, any>
    aggregation_name: string
    bucket_path?: string
}

// Schema 配置
export interface SchemaConfig {
    metrics: MetricConfig[]
    dimensions: DimensionConfig[]
}

// 数据集
export interface DashboardDataset {
    id: number
    dataset_name: string
    dataset_code: string
    es_index_name: string
    description: string
    is_commercial_only: boolean
    schema_config: SchemaConfig
}

// 获取数据集列表
export async function getDatasets(): Promise<DashboardDataset[]> {
    return await axios.get(`/api/v1/telemetry/dashboard/dataset/list`);
}

// 查询图表数据

function isBuiltinApiDashboardComponent(component: DashboardComponent) {
    return [
        API_STATS_DATASET_CODE,
        API_INVOKE_TREND_DATASET_CODE,
        API_TOTAL_METRIC_DATASET_CODE,
        API_INVOKE_TOTAL_METRIC_DATASET_CODE,
        API_KEY_INVOKE_STATS_DATASET_CODE
    ].includes(component.dataset_code)
}

function pad(value: number) {
    return String(value).padStart(2, '0')
}

function formatLocalDateTime(date: Date) {
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

function formatBucket(date: Date, granularity: 'day' | 'month') {
    const month = pad(date.getMonth() + 1)
    if (granularity === 'month') return `${date.getFullYear()}-${month}`
    return `${date.getFullYear()}-${month}-${pad(date.getDate())}`
}

function addBucket(date: Date, granularity: 'day' | 'month') {
    const next = new Date(date)
    if (granularity === 'month') {
        next.setMonth(next.getMonth() + 1, 1)
    } else {
        next.setDate(next.getDate() + 1)
    }
    return next
}

function getDateRangeFromQueryParams(queryParams: any[] = []) {
    const queryParam = queryParams.find(param => param.queryComponentParams || param.queryConditions)
    const pickerValue = queryParam?.queryComponentParams
    const defaultValue = queryParam?.queryConditions?.defaultValue || queryParam?.queryConditions
    const timeValue = pickerValue || defaultValue
    const now = new Date()
    let start: Date | undefined
    let end: Date | undefined
    let recentDays: number | undefined

    if (timeValue?.shortcutKey) {
        recentDays = Number(String(timeValue.shortcutKey).replace('last_', ''))
    } else if (timeValue?.recentDays) {
        recentDays = Number(timeValue.recentDays)
    }

    if (recentDays && timeValue?.type === TimeRangeType.RECENT_DAYS) {
        end = now
        start = new Date(now)
        start.setDate(start.getDate() - recentDays)
        start.setHours(0, 0, 0, 0)
        end.setHours(23, 59, 59, 999)
    } else if (timeValue?.startTime && timeValue?.endTime) {
        start = new Date(timeValue.startTime * 1000)
        end = new Date(timeValue.endTime * 1000)
    } else if (timeValue?.startDate && timeValue?.endDate) {
        const startStamp = Number(timeValue.startDate)
        const endStamp = Number(timeValue.endDate)
        start = new Date(startStamp > 9999999999 ? startStamp : startStamp * 1000)
        end = new Date(endStamp > 9999999999 ? endStamp : endStamp * 1000)
    } else if (recentDays) {
        end = now
        start = new Date(now)
        start.setDate(start.getDate() - recentDays)
        start.setHours(0, 0, 0, 0)
        end.setHours(23, 59, 59, 999)
    }

    const diffDays = start && end
        ? Math.ceil((end.getTime() - start.getTime()) / (24 * 60 * 60 * 1000))
        : recentDays
    const granularity: 'day' | 'month' = (diffDays || 180) > 90 ? 'month' : 'day'

    return { start, end, granularity }
}

function buildDateBuckets(start: Date | undefined, end: Date | undefined, granularity: 'day' | 'month', fallbackDates: string[]) {
    if (!start || !end) {
        if (fallbackDates.length) return fallbackDates
        return [formatBucket(new Date(), granularity)]
    }

    const buckets: string[] = []
    let cursor = new Date(start)
    if (granularity === 'month') {
        cursor = new Date(cursor.getFullYear(), cursor.getMonth(), 1)
    } else {
        cursor.setHours(0, 0, 0, 0)
    }
    const endBucket = formatBucket(end, granularity)

    while (formatBucket(cursor, granularity) <= endBucket) {
        buckets.push(formatBucket(cursor, granularity))
        cursor = addBucket(cursor, granularity)
    }

    return buckets
}

async function queryBuiltinApiDashboardChartData(
    component: DashboardComponent,
    queryParams: any[] = [],
    api_key_id?: string
): Promise<QueryDataResponse> {
    const { start, end, granularity } = getDateRangeFromQueryParams(queryParams)
    const queryGranularity = component.dataset_code === API_INVOKE_TREND_DATASET_CODE ? 'day' : granularity

    if (component.dataset_code === API_KEY_INVOKE_STATS_DATASET_CODE) {
        const stats = await getApiKeyInvokeStatsApi({
            api_key_id,
            start_time: start ? formatLocalDateTime(start) : undefined,
            end_time: end ? formatLocalDateTime(end) : undefined
        }) || []

        if (api_key_id) {
            return {
                dimensions: stats.map((item: any) => item.name),
                series: [
                    {
                        name: '调用次数',
                        data: stats.map((item: any) => item.count)
                    }
                ]
            }
        } else {
            return {
                dimensions: stats.map((item: any) => item.name),
                series: [
                    {
                        name: '调用次数',
                        data: stats.map((item: any) => ({
                            value: item.count,
                            api_key_id: item.api_key_id
                        }))
                    }
                ]
            }
        }
    }

    const stats = await getApiDashboardStatsApi({
        start_time: start ? formatLocalDateTime(start) : undefined,
        end_time: end ? formatLocalDateTime(end) : undefined,
        granularity: queryGranularity
    })

    if (component.dataset_code === API_TOTAL_METRIC_DATASET_CODE) {
        return {
            value: stats.api_key.total || 0,
            title: 'API数',
            unit: '',
            trend: { value: 0, direction: 'flat', label: '' },
            format: { decimalPlaces: 0, thousandSeparator: true }
        }
    }

    if (component.dataset_code === API_INVOKE_TOTAL_METRIC_DATASET_CODE) {
        return {
            value: stats.api_invoke.total || 0,
            title: 'API调用次数',
            unit: '',
            trend: { value: 0, direction: 'flat', label: '' },
            format: { decimalPlaces: 0, thousandSeparator: true }
        }
    }

    if (component.dataset_code === API_STATS_DATASET_CODE) {
        return {
            dimensions: ['API总数', '启用API数'],
            series: [
                {
                    name: 'API数量',
                    data: [stats.api_key.total || 0, stats.api_key.enabled || 0]
                }
            ]
        }
    }

    const trend = stats.api_invoke.trend || []
    const trendMap = new Map(trend.map(item => [item.date, item.count || 0]))
    const dimensions = buildDateBuckets(start, end, queryGranularity, trend.map(item => item.date))

    return {
        dimensions,
        series: [
            {
                name: 'API调用次数',
                data: dimensions.map(date => trendMap.get(date) || 0)
            }
        ]
    }
}

function transformStackedData(resData: any) {
    const { value, dimensions: rawDimensions } = resData;
    const groups: string[] = [];
    const seriesKeys: string[] = [];
    const dataMap: Record<string, Record<string, number>> = {};

    rawDimensions.forEach((dim: string[], index: number) => {
        const seriesName = dim[dim.length - 1];
        const groupName = dim.slice(0, -1).join('\n');
        const val = value[index][0];

        if (!groups.includes(groupName)) groups.push(groupName);
        if (!seriesKeys.includes(seriesName)) seriesKeys.push(seriesName);

        if (!dataMap[groupName]) dataMap[groupName] = {};
        dataMap[groupName][seriesName] = val;
    });

    const series = seriesKeys.map(name => ({
        name,
        data: groups.map(group => dataMap[group][name] ?? null)
    }));

    return { dimensions: groups, series };
}

function transformNormalData(resData: any, component: DashboardComponent) {
    const dimensions = resData.dimensions.map((name: string[]) => name.join('\n'));
    const metrics = component.data_config.metrics || [];
    const series = metrics.map((m, idx) => ({
        name: m.displayName.length > 24 ? m.displayName.slice(0, 24) + '...' : m.displayName,
        data: resData.value.map((val: any[]) => val[idx])
    }));

    return { dimensions, series };
}

export async function queryChartData(params: {
    useId: boolean,
    component: DashboardComponent,
    dashboardId: string,
    queryParams?: any,
    api_key_id?: string
}): Promise<QueryDataResponse> {
    const { component, useId, dashboardId, queryParams, api_key_id } = params;

    if (isBuiltinApiDashboardComponent(component)) {
        return queryBuiltinApiDashboardChartData(component, queryParams || [], api_key_id)
    }

    const resData = await axios.post(`/api/v1/telemetry/dashboard/component/query`, {
        dashboard_id: dashboardId,
        component_data: useId ? undefined : component,
        component_id: useId ? component.id : undefined,
        time_filters: (queryParams || [])
            .filter(p => p.queryComponentParams || (p.queryConditions && p.queryConditions.hasDefaultValue)) // all
            .map(({ queryComponentParams: p, queryConditions: q }) => {
                if (p) {
                    return {
                        type: p.shortcutKey ? TimeRangeType.RECENT_DAYS : TimeRangeType.CUSTOM,
                        mode: p.isDynamic ? TimeRangeMode.Dynamic : TimeRangeMode.Fixed,
                        recentDays: p.shortcutKey ? Number(p.shortcutKey.replace('last_', '')) : undefined,
                        startDate: p.startTime,
                        endDate: p.endTime,
                    }
                } else if (q) {
                    return q.defaultValue
                }
            })
    });

    if (!resData?.value?.length) return null

    const isStacked = !!component.data_config.stackDimension?.fieldId;
    const { dimensions, series } = isStacked
        ? transformStackedData(resData)
        : transformNormalData(resData, component);

    // console.log('query params :>> ', dimensions, series);

    const chartType = params.component.type

    // 根据图表类型返回对应的 数据
    switch (chartType) {
        case ChartType.Bar:
        case ChartType.StackedBar:
        case ChartType.GroupedBar:
        case ChartType.HorizontalBar:
        case ChartType.StackedHorizontalBar:
        case ChartType.GroupedHorizontalBar:
        case ChartType.Line:
        case ChartType.Area:
        case ChartType.StackedLine:
        case ChartType.StackedArea:
            return {
                dimensions,// xAxis.data
                series // legend && series(chart line) 
            }
        case ChartType.Pie:
        case ChartType.Donut:
            return {
                dimensions: [],
                series: [
                    {
                        name: '',
                        data: dimensions.map((name, index) => ({
                            name: name,
                            value: resData.value[index][0]
                        }))
                    }
                ]
            }
        case ChartType.Metric:
            return {
                value: resData.value[0]?.[0] ?? 0,
                title: series[0]?.name || '',
                unit: '',
                trend: { value: 0, direction: 'up', label: '' },
                format: { decimalPlaces: 2, thousandSeparator: true }
            };
    }
}

// 获取字段枚举列表
export async function getFieldEnums({ dataset_code, field, page, pageSize = 20, keyword = "" }: {
    dataset_code: string
    field: string
    page: number
    pageSize?: number
    keyword?: string
}): Promise<any> {
    return await axios.get(`/api/v1/telemetry/dashboard/dataset/field/enums`, {
        params: {
            index_name: dataset_code,
            field,
            page,
            size: pageSize,
            keyword
        }
    });
}
