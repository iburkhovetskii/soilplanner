import { useCallback } from 'react'
import { api } from '@/api/client'
import { useTargetsStore } from '@/stores/targets'
import { useResultsStore, type OptimizationResult } from '@/stores/results'

/** Состояние фонового задания оптимизации (GET /api/jobs/{job_id}). */
interface OptimizationJob {
  job_id: string
  status: 'queued' | 'running' | 'done' | 'failed'
  attempts: number
  result: OptimizationResult | null
  error: string | null
}

const POLL_INTERVAL_MS = 2000
// Сколько подряд неудачных опросов терпим (сетевые сбои бывают временными).
const MAX_POLL_ERRORS = 5

/**
 * Shared hook for running optimization.
 * Используется как на TargetsPage (кнопка "Запустить оптимизацию"), так и на ResultsPage.
 * Возвращает run() — async-функция запуска; статус и результат хранятся в useResultsStore.
 */
export function useOptimizationRun() {
  const {
    cropTargets, planningYear, hardRatio, softRatio,
    weightCompactness, weightAdjacency, weightFactorScore,
  } = useTargetsStore()
  const { isRunning, statusMessage, setResult, setRunMeta, setRunning, setStatusMessage } =
    useResultsStore()

  const run = useCallback(async (
    overrides?: {
      cropTargetsOverride?: Record<string, Record<string, number>>
      planningYearOverride?: number
      fieldOverridesOverride?: Record<string, string>
    },
  ): Promise<boolean> => {
    setRunning(true)
    setStatusMessage('Запуск оптимизации...')

    const effectiveTargets = overrides?.cropTargetsOverride ?? cropTargets
    const effectiveYear = overrides?.planningYearOverride ?? planningYear ?? 2026
    const effectiveFieldOverrides = overrides?.fieldOverridesOverride ?? {}

    // Контекст запуска: хозяйства из целей, год, уникальный id и время.
    const runId = makeRunId()
    setRunMeta({
      runId,
      runAt: Date.now(),
      planningYear: effectiveYear,
      farms: Object.keys(effectiveTargets),
    })

    let success = false
    try {
      const { job_id: jobId } = await api.post<{ job_id: string }>('/optimization/jobs', {
        crop_targets:
          Object.keys(effectiveTargets).length > 0 ? effectiveTargets : null,
        hard_ratio: hardRatio,
        soft_ratio: softRatio,
        planning_year: effectiveYear,
        weight_compactness: weightCompactness,
        weight_adjacency: weightAdjacency,
        weight_factor_score: weightFactorScore,
        field_overrides:
          Object.keys(effectiveFieldOverrides).length > 0 ? effectiveFieldOverrides : null,
        run_id: runId,
      })
      const queuedMessage = `Задание ${jobId.slice(0, 8)} в очереди...`
      setStatusMessage(queuedMessage)

      // Опрашиваем статус задания, пока оно не завершится (done/failed).
      let pollErrors = 0
      while (true) {
        await new Promise((resolve) => setTimeout(resolve, POLL_INTERVAL_MS))
        let job: OptimizationJob
        try {
          job = await api.get<OptimizationJob>(`/jobs/${jobId}`)
          pollErrors = 0
        } catch (err) {
          if (++pollErrors >= MAX_POLL_ERRORS) throw err
          continue
        }
        if (job.status === 'queued') {
          setStatusMessage(queuedMessage)
        } else if (job.status === 'running') {
          setStatusMessage(`Расчёт плана... (попытка ${job.attempts})`)
        } else if (job.status === 'done') {
          // Неуспешный результат (план не найден) тоже кладём в стор —
          // ResultsPage показывает причину по result.success === false.
          if (job.result) {
            setResult(job.result)
            success = true
            if (!job.result.success) setStatusMessage(job.result.message || 'План не найден')
          }
          break
        } else {
          setStatusMessage(`Ошибка: ${job.error ?? 'unknown'}`)
          return false
        }
      }
    } catch (err) {
      setStatusMessage(`Ошибка: ${err instanceof Error ? err.message : 'unknown'}`)
      return false
    } finally {
      setRunning(false)
    }
    if (!success) {
      setStatusMessage('Расчёт закончился, но ответ не удалось прочитать')
    }
    return success
  }, [
    cropTargets,
    planningYear,
    hardRatio,
    softRatio,
    weightCompactness,
    weightAdjacency,
    weightFactorScore,
    setResult,
    setRunMeta,
    setRunning,
    setStatusMessage,
  ])

  return { run, isRunning, statusMessage }
}

/** Короткий уникальный id запуска (8 hex-символов). */
function makeRunId(): string {
  const c = globalThis.crypto
  if (c?.randomUUID) return c.randomUUID().slice(0, 8)
  return Math.random().toString(16).slice(2, 10)
}
