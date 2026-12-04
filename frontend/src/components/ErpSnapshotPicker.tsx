import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/api/client'
import { useSnapshots, type ErpFarm, type SnapshotSummary } from '@/hooks/useErpSnapshots'

const selectClass = 'mt-1 block max-w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm'
const buttonClass = 'rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm font-medium hover:bg-stone-50 disabled:opacity-50'

function ImportVersion({ onImported }: { onImported: (id: string) => void }) {
  const cache = useQueryClient()
  const catalog = useQuery<ErpFarm[]>({
    queryKey: ['erp-catalog'],
    queryFn: () => api.get('/erp/farms'),
    staleTime: 0,
    retry: false,
  })
  const [selectedKey, setSelectedKey] = useState('')
  const versions = (catalog.data ?? []).flatMap((farm) =>
    farm.snapshots.map(({ season, version }) => ({
      key: JSON.stringify([farm.farm_id, season, version]),
      label: `${farm.name} (${farm.farm_id}) · ${season} · ${version}`,
      request: { farm_id: farm.farm_id, season, version },
    })),
  )
  const selected = versions.find((v) => v.key === selectedKey) ?? versions[0]
  const importer = useMutation({
    mutationFn: (revision: ErpFarm['snapshots'][number] & { farm_id: string }) =>
      api.post<SnapshotSummary>('/erp/snapshots/import', revision),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['erp-snapshots'] }),
  })
  return (
    <div className="space-y-2 border-t border-stone-100 pt-3">
      {catalog.isFetching && <p role="status">Загрузка каталога ERP…</p>}
      {catalog.isError && <p role="alert" className="text-red-700">Не удалось загрузить каталог ERP.</p>}
      {catalog.isSuccess && !versions.length && <p>В каталоге ERP нет доступных версий.</p>}
      {!!versions.length && (
        <div className="flex flex-wrap items-end gap-3">
          <label>Версия в ERP
            <select className={selectClass} value={selected.key} disabled={importer.isPending}
              onChange={(e) => { setSelectedKey(e.target.value); importer.reset() }}>
              {versions.map((v) => <option key={v.key} value={v.key}>{v.label}</option>)}
            </select>
          </label>
          <button className={buttonClass} disabled={importer.isPending}
            onClick={() => importer.mutate(selected.request, { onSuccess: (s) => onImported(s.snapshot_id) })}>
            {importer.isPending ? 'Импортируем…' : 'Импортировать снимок'}
          </button>
        </div>
      )}
      {importer.isError && <p role="alert" className="text-red-700">Ошибка импорта. {importer.error.message}</p>}
    </div>
  )
}

export default function ErpSnapshotPicker({ snapshotId, onSelect, disabled }: {
  snapshotId: string | null
  onSelect: (id: string) => void
  disabled: boolean
}) {
  const saved = useSnapshots()
  const [showCatalog, setShowCatalog] = useState(false)
  return (
    <section className="space-y-3 rounded-xl border border-stone-200 bg-white p-4 text-sm">
      <div className="flex flex-wrap items-end gap-3">
        <label>Сохранённый снимок
          <select className={selectClass} value={snapshotId ?? ''} disabled={disabled}
            onChange={(e) => { onSelect(e.target.value); setShowCatalog(false) }}>
            <option value="">Выберите снимок</option>
            {snapshotId && !saved.data?.some((s) => s.snapshot_id === snapshotId) &&
              <option value={snapshotId}>{snapshotId}</option>}
            {saved.data?.map((s) => (
              <option key={s.snapshot_id} value={s.snapshot_id}>
                {s.farm_name} ({s.farm_id}) · {s.season} · {s.version}
              </option>
            ))}
          </select>
        </label>
        <button className={buttonClass} disabled={disabled} aria-expanded={showCatalog}
          onClick={() => setShowCatalog(!showCatalog)}>
          {showCatalog ? 'Закрыть каталог ERP' : 'Каталог ERP'}
        </button>
      </div>
      {saved.isLoading && <p role="status">Загрузка сохранённых снимков…</p>}
      {saved.isError && <p role="alert" className="text-red-700">Не удалось загрузить список сохранённых снимков.</p>}
      {saved.data?.length === 0 && <p className="text-stone-600">Для первого расчёта импортируйте снимок из каталога ERP.</p>}
      {showCatalog && !disabled && <ImportVersion onImported={(id) => { onSelect(id); setShowCatalog(false) }} />}
    </section>
  )
}
