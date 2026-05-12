// 核心功能：
// 1. 协调整个布局流程
// 2. 调用 ELK 计算布局
// 3. 应用布局到节点
// 4. 更新视口
// 5. 触发历史记录

// src/workflow/use-workflow-organize.ts

import { useCallback, type Dispatch, type SetStateAction } from 'react'
import { useReactFlow, type Edge, type Node } from '@xyflow/react'
import { getLayoutByELK } from './elk-layout'

export type WorkflowOrganizeOptions = {
  nodes: Node[]
  edges: Edge[]
  setNodes: Dispatch<SetStateAction<Node[]>>
  takeSnapshot: () => void
}

export function useWorkflowOrganize({
  nodes,
  edges,
  setNodes,
  takeSnapshot,
}: WorkflowOrganizeOptions) {
  const { fitView } = useReactFlow()

  const handleLayout = useCallback(async () => {
    if (!nodes?.length) return

    try {
      // 计算布局
      const layout = await getLayoutByELK(nodes, edges)

      // 保存撤销快照
      takeSnapshot()

      // 应用布局
      setNodes(currentNodes =>
        currentNodes.map(node => {
          const pos = layout.nodes.get(node.id)
          if (!pos) return node

          return {
            ...node,
            position: {
              x: pos.x,
              y: pos.y,
            },
          }
        })
      )

      // fitView 会在下一帧触发，确保节点位置已更新
      requestAnimationFrame(() => {
        fitView({ duration: 300, padding: 0.2 })
      })
    } catch (error) {
      console.error('workflow layout failed:', error)
    }
  }, [nodes, edges, setNodes, takeSnapshot, fitView])

  return { handleLayout }
}
