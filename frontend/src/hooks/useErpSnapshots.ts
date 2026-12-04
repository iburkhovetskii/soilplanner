import { useQuery } from '@tanstack/react-query'
import { api } from '@/api/client'

export interface SnapshotSummary {
  snapshot_id: string
  farm_id: string
  farm_name: string
  season: number
  version: string
  rules_version: string
}

export interface SavedSnapshot extends SnapshotSummary {
  snapshot: {
    fields: {
      field_id: string
      subdivision: string
      area_ha: number
      crop_history: { season: number; crop_id: string }[]
    }[]
    crop_targets_ha: Record<string, number>
    agro_rules: { crops: { crop_id: string; name: string }[] }
  }
}

export interface ErpFarm {
  farm_id: string
  name: string
  snapshots: { season: number; version: string }[]
}

export function useSnapshots() {
  return useQuery<SnapshotSummary[]>({
    queryKey: ['erp-snapshots'],
    queryFn: () => api.get('/erp/snapshots'),
    staleTime: 0,
  })
}

export function useSavedSnapshot(snapshotId: string | null) {
  return useQuery<SavedSnapshot>({
    queryKey: ['erp-snapshot', snapshotId],
    queryFn: () => api.get(`/erp/snapshots/${encodeURIComponent(snapshotId!)}`),
    enabled: !!snapshotId,
    staleTime: Infinity,
  })
}
