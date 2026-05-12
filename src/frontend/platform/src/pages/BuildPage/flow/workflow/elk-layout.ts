// 核心功能：
// 1. ELK 引擎懒加载
// 2. 布局配置（ROOT_LAYOUT_OPTIONS）
// 3. 图构建（buildPortAwareGraph）
// 4. 布局计算（getLayoutByELK）
// 5. 结果解析（collectLayout + normaliseBounds）

// src/workflow/elk-layout.ts

import ELK from 'elkjs/lib/elk.bundled.js'
import type { Node, Edge } from '@xyflow/react'

let elk: ELK | undefined

async function getELK(): Promise<ELK> {
  if (!elk) {
    elk = new ELK()
  }
  return elk
}

export const LAYOUT_OPTIONS = {
  'elk.algorithm': 'layered',
  'elk.direction': 'RIGHT',
  'elk.layered.spacing.nodeNodeBetweenLayers': '120',
  'elk.spacing.nodeNode': '100',
  'elk.edgeRouting': 'SPLINES',
  'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF',
  'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
  'elk.layered.layering.strategy': 'NETWORK_SIMPLEX',
  'elk.separateConnectedComponents': 'true',
  'elk.layered.thoroughness': '10',
}

export type LayoutResult = {
  nodes: Map<string, { x: number; y: number; width: number; height: number }>
  bounds: { minX: number; minY: number; maxX: number; maxY: number }
}

export async function getLayoutByELK(
  nodes: Node[],
  edges: Edge[]
): Promise<LayoutResult> {
  if (!nodes.length) {
    return {
      nodes: new Map(),
      bounds: { minX: 0, minY: 0, maxX: 0, maxY: 0 },
    }
  }

  // 1. 构建 ELK 图
  const nodeIds = new Set(nodes.map(node => node.id))
  const elkNodes = nodes.map(node => {
    const measured = (node as Node & { measured?: { width?: number; height?: number } }).measured

    return {
      id: node.id,
      width: node.width ?? measured?.width ?? 240,
      height: node.height ?? measured?.height ?? 100,
    }
  })

  const elkEdges = edges
    .filter(edge => nodeIds.has(edge.source) && nodeIds.has(edge.target))
    .map(edge => ({
      id: edge.id,
      sources: [edge.source],
      targets: [edge.target],
    }))

  const graph = {
    id: 'root',
    layoutOptions: LAYOUT_OPTIONS,
    children: elkNodes,
    edges: elkEdges,
  }

  // 2. 计算布局
  const layoutedGraph = await (await getELK()).layout(graph)

  // 3. 解析结果
  const result = new Map<string, { x: number; y: number; width: number; height: number }>()
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity

  layoutedGraph.children?.forEach(child => {
    const x = child.x ?? 0
    const y = child.y ?? 0
    const w = child.width ?? 240
    const h = child.height ?? 100

    result.set(child.id, { x, y, width: w, height: h })

    minX = Math.min(minX, x)
    minY = Math.min(minY, y)
    maxX = Math.max(maxX, x + w)
    maxY = Math.max(maxY, y + h)
  })

  if (!result.size) {
    return {
      nodes: new Map(),
      bounds: { minX: 0, minY: 0, maxX: 0, maxY: 0 },
    }
  }

  // 4. 归一化（偏移至 0,0）
  const normalized: LayoutResult['nodes'] = new Map()
  result.forEach((info, id) => {
    normalized.set(id, {
      ...info,
      x: info.x - minX,
      y: info.y - minY,
    })
  })

  return {
    nodes: normalized,
    bounds: {
      minX: 0,
      minY: 0,
      maxX: maxX - minX,
      maxY: maxY - minY,
    },
  }
}
