import { useEffect } from 'react'
import { useWorkflowOrganize, type WorkflowOrganizeOptions } from './use-workflow-organize'

export function useShortcuts(options: WorkflowOrganizeOptions) {
  const { handleLayout } = useWorkflowOrganize(options)

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.shiftKey && event.key.toLowerCase() === 'u') {
        event.preventDefault()
        handleLayout()
      }
    }

    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [handleLayout])
}
