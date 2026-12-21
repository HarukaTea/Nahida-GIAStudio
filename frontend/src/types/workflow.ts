export interface WorkflowStage {
  id: string
  title: string
  output: string
  check: string
  where: string
}
export interface WorkflowField {
  id: string
  label: string
  question: string
  required: boolean
}
export interface WorkflowQuestion {
  field: string
  label?: string
  question: string
  reason?: string
}
export interface WorkflowGuidePayload {
  brief: Record<string, string>
  fields: WorkflowField[]
  stages: WorkflowStage[]
  currentStage: WorkflowStage
  missingQuestions: WorkflowQuestion[]
  readyForConcept: boolean
  nextQuestions: WorkflowQuestion[]
  instructions: string
  capabilityNote: string
}
export interface WorkflowReviewPayload extends WorkflowGuidePayload {
  summary: string
  questions: WorkflowQuestion[]
  concepts: string[]
  risks: string[]
  mode: 'offline' | 'ai'
}
