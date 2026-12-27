import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap } from './client'
import type { S } from './client'

const POLL_FAST = 1000

// ── Config ──────────────────────────────────────────────────────────────────────
export const useConfig = () =>
  useQuery({ queryKey: ['config'], queryFn: () => unwrap(api.GET('/api/config')), refetchInterval: 15000 })

export const useLabelStudio = () =>
  useQuery({
    queryKey: ['ls-status'],
    queryFn: () => unwrap(api.GET('/api/labelstudio/status')),
    refetchInterval: 10000,
  })

export const useFolders = (domain: string | undefined) =>
  useQuery({
    queryKey: ['folders', domain],
    enabled: !!domain,
    queryFn: () => unwrap(api.GET('/api/products/{domain}/folders', { params: { path: { domain: domain! } } })),
  })

export const useFolderImages = (folder: string | undefined) =>
  useQuery({
    queryKey: ['folder-images', folder],
    enabled: !!folder,
    queryFn: () => unwrap(api.GET('/api/folders/images', { params: { query: { folder: folder! } } })),
  })

// ── Jobs ────────────────────────────────────────────────────────────────────────
export function useJob(jobId: string | null | undefined, pollInBackground = false) {
  return useQuery({
    queryKey: ['job', jobId],
    refetchIntervalInBackground: pollInBackground,
    enabled: !!jobId,
    queryFn: () => unwrap(api.GET('/api/jobs/{job_id}', { params: { path: { job_id: jobId! } } })),
    refetchInterval: (q) => (q.state.data?.status === 'done' || q.state.data?.status === 'failed' ? false : POLL_FAST),
  })
}

// ── Inspect ─────────────────────────────────────────────────────────────────────
export const useRuns = (domain: string) =>
  useQuery({
    queryKey: ['runs', domain],
    queryFn: () => unwrap(api.GET('/api/runs', { params: { query: { domain } } })),
  })

export const useRun = (run: string | undefined) =>
  useQuery({
    queryKey: ['run', run],
    enabled: !!run,
    queryFn: () => unwrap(api.GET('/api/runs/{run}', { params: { path: { run: run! } } })),
  })

export function useStartInspection() {
  return useMutation({
    mutationFn: (body: S['InspectionRequest']) => unwrap(api.POST('/api/inspections', { body })),
  })
}

export function useBuildReport() {
  return useMutation({
    mutationFn: (run: string) => unwrap(api.POST('/api/runs/{run}/report', { params: { path: { run } } })),
  })
}

export async function uploadImages(domain: string, files: File[]): Promise<S['UploadResult']> {
  const form = new FormData()
  form.append('domain', domain)
  files.forEach((f) => form.append('files', f))
  const res = await fetch('/api/uploads', { method: 'POST', body: form })
  const body = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `Upload failed (${res.status})`)
  return body
}

export const inspectSingle = (body: S['SingleRequest']) => unwrap(api.POST('/api/inspect/single', { body }))

// ── Review ──────────────────────────────────────────────────────────────────────
export const useReviewDefaults = () =>
  useQuery({ queryKey: ['review-defaults'], queryFn: () => unwrap(api.GET('/api/review/defaults')) })

export const useReviewRuns = (domain: string) =>
  useQuery({
    queryKey: ['review-runs', domain],
    queryFn: () => unwrap(api.GET('/api/review/{domain}/runs', { params: { path: { domain } } })),
  })

export const useQueuePreview = (domain: string, run: string | undefined, params: S['QueueParams'] | null) =>
  useQuery({
    queryKey: ['queue-preview', domain, run, params],
    enabled: !!run && !!params && params.review_min < params.accept_min,
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.POST('/api/runs/{run}/review-queue/preview', {
          params: { path: { run: run! }, query: { domain } },
          body: params!,
        }),
      ),
  })

export function useSendQueue(domain: string) {
  return useMutation({
    mutationFn: ({ run, body }: { run: string; body: S['SendRequest'] }) =>
      unwrap(api.POST('/api/runs/{run}/review-queue/send', { params: { path: { run }, query: { domain } }, body })),
  })
}

export const getReviewProgress = (domain: string, run?: string) =>
  unwrap(api.GET('/api/review/{domain}/progress', { params: { path: { domain }, query: { run } } }))

export const useReviewProgress = (domain: string, run?: string) =>
  useQuery({
    queryKey: ['review-progress', domain, run],
    queryFn: () => getReviewProgress(domain, run),
    refetchInterval: (query) => query.state.data?.remaining ? 10000 : 30000,
    refetchOnWindowFocus: 'always',
  })

export function useCollect(domain: string, run?: string) {
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/review/{domain}/collect', { params: { path: { domain }, query: { run } } })),
  })
}

export const useCorrections = (domain: string, run?: string) =>
  useQuery({
    queryKey: ['corrections', domain, run],
    queryFn: () => unwrap(api.GET('/api/review/{domain}/corrections', { params: { path: { domain }, query: { run } } })),
  })

// ── Retrain ─────────────────────────────────────────────────────────────────────
export const useRetrainJob = () =>
  useQuery({
    queryKey: ['retrain-job'],
    queryFn: () => unwrap(api.GET('/api/retrain/job')),
    refetchInterval: (q) => (q.state.data?.state === 'running' ? 2000 : 10000),
  })

export const useReadiness = (domain: string, epochs: number) =>
  useQuery({
    queryKey: ['readiness', domain, epochs],
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(api.GET('/api/retrain/{domain}/readiness', { params: { path: { domain }, query: { epochs } } })),
  })

export const useRetrainHistory = (domain: string) =>
  useQuery({
    queryKey: ['retrain-history', domain],
    queryFn: () => unwrap(api.GET('/api/retrain/{domain}/history', { params: { path: { domain } } })),
  })

export function useRetrainActions() {
  const qc = useQueryClient()
  const done = (job: S['RetrainJob']) => {
    qc.setQueryData(['retrain-job'], job)
    void qc.invalidateQueries({ queryKey: ['readiness'] })
    void qc.invalidateQueries({ queryKey: ['retrain-history'] })
    void qc.invalidateQueries({ queryKey: ['config'] })
  }
  return {
    start: useMutation({
      mutationFn: (body: S['StartRetrain']) => unwrap(api.POST('/api/retrain', { body })),
      onSuccess: done,
    }),
    stop: useMutation({ mutationFn: () => unwrap(api.POST('/api/retrain/job/stop')), onSuccess: done }),
    dismiss: useMutation({ mutationFn: () => unwrap(api.POST('/api/retrain/job/dismiss')), onSuccess: done }),
  }
}

// ── Audit ───────────────────────────────────────────────────────────────────────
export const useQuality = (domain: string) =>
  useQuery({
    queryKey: ['quality', domain],
    queryFn: () => unwrap(api.GET('/api/audit/{domain}/quality', { params: { path: { domain } } })),
  })

export const useHistoryList = (domain: string) =>
  useQuery({
    queryKey: ['history-list', domain],
    queryFn: () => unwrap(api.GET('/api/audit/{domain}/history', { params: { path: { domain } } })),
  })

export const useHistoryDetail = (domain: string, run: string | undefined) =>
  useQuery({
    queryKey: ['history-detail', domain, run],
    enabled: !!run,
    queryFn: () =>
      unwrap(api.GET('/api/audit/{domain}/history/{run}', { params: { path: { domain, run: run! } } })),
  })

export const useBatches = (domain: string) =>
  useQuery({
    queryKey: ['batches', domain],
    queryFn: () => unwrap(api.GET('/api/audit/{domain}/reviews', { params: { path: { domain } } })),
  })

export const useBatchDetail = (domain: string, exportId: string | undefined) =>
  useQuery({
    queryKey: ['batch-detail', domain, exportId],
    enabled: !!exportId,
    queryFn: () =>
      unwrap(api.GET('/api/audit/{domain}/reviews/{export}', { params: { path: { domain, export: exportId! } } })),
  })

export const useReviewImage = (domain: string, exportId: string | undefined, image: string | undefined) =>
  useQuery({
    queryKey: ['review-image', domain, exportId, image],
    enabled: !!exportId && !!image,
    queryFn: () =>
      unwrap(
        api.GET('/api/audit/{domain}/reviews/{export}/images/{image}', {
          params: { path: { domain, export: exportId!, image: image! } },
        }),
      ),
  })

export const useReports = () =>
  useQuery({ queryKey: ['reports'], queryFn: () => unwrap(api.GET('/api/audit/reports')) })

export function useGenerateReport() {
  return useMutation({ mutationFn: () => unwrap(api.POST('/api/audit/reports')) })
}
