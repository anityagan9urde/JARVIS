// Tasks and their steps. Steps go one level deep, so a flat list becomes a list of tasks, each with its steps.

type Node = { id: string; parent_id: string | null; status: string; created_at: string }

/** Group `shown` into tasks with their steps, taking steps from `all`. A step whose task is not shown stands alone. */
export function taskTree<T extends Node>(shown: T[], all: T[]): { task: T; steps: T[] }[] {
  const shownIds = new Set(shown.map((item) => item.id))
  return shown
    .filter((item) => !item.parent_id || !shownIds.has(item.parent_id))
    .map((task) => ({
      task,
      steps: task.parent_id ? [] : all.filter((item) => item.parent_id === task.id).sort((a, b) => a.created_at.localeCompare(b.created_at)),
    }))
}

export function stepProgress(steps: Node[]): string {
  if (!steps.length) return ''
  return steps.filter((step) => step.status === 'done').length + ' of ' + steps.length + ' steps done'
}

export function nextStep<T extends Node>(steps: T[]): T | undefined {
  return steps.find((step) => step.status === 'open')
}
