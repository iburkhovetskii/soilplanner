import { useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import {
  useCropTargetsPerFarm, useYears, useAllOptimizableCultures, useFarmFields, useNonTargetCategories,
} from '@/hooks/useData'
import { useSavedSnapshot } from '@/hooks/useErpSnapshots'
import { useTargetsStore } from '@/stores/targets'
import { useResultsStore } from '@/stores/results'
import { useOptimizationRun } from '@/hooks/useOptimizationRun'
import { PLANNING_YEAR } from '@/config'
import MetricCard from '@/components/shared/MetricCard'
import LoadingSpinner from '@/components/shared/LoadingSpinner'
import ErpSnapshotPicker from '@/components/ErpSnapshotPicker'
import { Play, Plus, RotateCcw, X } from 'lucide-react'

const selectClass = 'mt-1 block rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm'

export default function SinglePlanPage() {
  const [search, setSearch] = useSearchParams()
  const snapshotId = search.get('snapshot_id')
  const erp = !!snapshotId || search.get('source') === 'erp'
  const isRunning = useResultsStore((s) => s.isRunning)
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-stone-900">Планирование одного хозяйства</h2>
          <p className="mt-1 text-sm text-stone-500">
            Быстрый расчёт для отдельного хозяйства. Решение находится за секунды
            (вместо минут для всех хозяйств сразу) и редко упирается в тайм-аут.
          </p>
        </div>
        <fieldset disabled={isRunning}>
          <legend className="mb-1 text-sm text-stone-600">Источник данных</legend>
          <div className="inline-flex gap-1 rounded-lg border border-stone-300 bg-white p-1">
            {[
              { label: 'Данные из файлов', erp: false },
              { label: 'Снимок ERP', erp: true },
            ].map((option) => (
              <button key={option.label} type="button" aria-pressed={erp === option.erp}
                onClick={() => { if (erp !== option.erp) setSearch(option.erp ? { source: 'erp' } : {}) }}
                className={`rounded-md px-3 py-1.5 text-sm font-medium disabled:opacity-50 ${
                  erp === option.erp ? 'bg-primary-600 text-white' : 'text-stone-700 hover:bg-stone-100'
                }`}>
                {option.label}
              </button>
            ))}
          </div>
        </fieldset>
      </div>
      {erp ? (
        <>
          <ErpSnapshotPicker snapshotId={snapshotId} disabled={isRunning}
            onSelect={(id) => setSearch(id ? { snapshot_id: id } : { source: 'erp' })} />
          {snapshotId && <SnapshotPlan key={snapshotId} snapshotId={snapshotId} />}
        </>
      ) : <FilePlan />}
    </div>
  )
}

function FilePlan() {
  const { data: years } = useYears()
  const { planningYear, setPlanningYear } = useTargetsStore()
  const year = planningYear ?? PLANNING_YEAR
  const yearOptions = Array.from(new Set([year, PLANNING_YEAR, ...(years ?? [])])).sort((a, b) => b - a)
  const targets = useCropTargetsPerFarm(year)
  const farms = Object.keys(targets.data ?? {}).sort()
  const [choice, setChoice] = useState('')
  const farm = farms.includes(choice) ? choice : farms[0]
  const { data: fields } = useFarmFields(farm, year)
  const { data: cultures } = useAllOptimizableCultures()
  const isRunning = useResultsStore((s) => s.isRunning)
  if (targets.isLoading) return <LoadingSpinner />
  return (
    <>
      <div className="flex flex-wrap items-end gap-3 text-sm text-stone-600">
        <label>Хозяйство
          <select className={selectClass} value={farm ?? ''} disabled={isRunning} onChange={(e) => setChoice(e.target.value)}>
            {farms.map((name) => <option key={name}>{name}</option>)}
          </select>
        </label>
        <label>Год планирования
          <select className={selectClass} value={year} disabled={isRunning} onChange={(e) => setPlanningYear(Number(e.target.value))}>
            {yearOptions.map((y) => <option key={y}>{y}</option>)}
          </select>
        </label>
      </div>
      {targets.isError && <p role="alert" className="text-sm text-red-700">Не удалось загрузить цели из файлов.</p>}
      {targets.isSuccess && !farm && <p className="text-sm text-stone-600">За выбранный год нет хозяйств с целями.</p>}
      {farm && targets.data && (
        <PlanEditor key={JSON.stringify([farm, year])} selectedFarm={farm} effectiveYear={year}
          initialTargets={targets.data[farm]} farmFields={fields} allCultures={cultures} />
      )}
    </>
  )
}

function SnapshotPlan({ snapshotId }: { snapshotId: string }) {
  const snapshot = useSavedSnapshot(snapshotId)
  if (snapshot.isLoading) return <LoadingSpinner />
  const saved = snapshot.data
  if (!saved) return <p role="alert" className="text-sm text-red-700">Не удалось открыть выбранный снимок.</p>
  const data = saved.snapshot
  const names = new Map(data.agro_rules.crops.map((c) => [c.crop_id, c.name]))
  const targets = Object.fromEntries(Object.entries(data.crop_targets_ha).map(([id, ha]) => [names.get(id)!, ha]))
  const fields = data.fields.map((field) => {
    const crop = field.crop_history.find((h) => h.season === saved.season)
    return { ...field, culture: crop ? names.get(crop.crop_id) : null }
  })
  return (
    <>
      <div className="space-y-2 rounded-xl border border-stone-200 bg-white p-4">
        <h3 className="font-semibold">{saved.farm_name} · Сезон {saved.season} · Полей {fields.length}</h3>
        <p className="text-sm text-stone-700">
          Снимок ERP <b>{saved.version}</b> · Правила <b>{saved.rules_version}</b>. Поля, цели, история
          и контуры для расчёта, проверки и карты берутся из этого снимка.
        </p>
        <p className="break-all text-xs text-stone-500">ID снимка {saved.snapshot_id}</p>
        <Link className="text-sm text-primary-700 underline" to={`/map?snapshot_id=${encodeURIComponent(snapshotId)}`}>
          Открыть карту снимка
        </Link>
      </div>
      <PlanEditor selectedFarm={saved.farm_name} effectiveYear={saved.season} initialTargets={targets}
        farmFields={fields} allCultures={Array.from(names.values())} snapshotId={snapshotId} />
    </>
  )
}

interface PlanEditorProps {
  selectedFarm: string
  effectiveYear: number
  initialTargets: Record<string, number>
  farmFields?: { field_id: string; subdivision: string | null; culture?: string | null; area_ha: number | null }[]
  allCultures?: string[]
  snapshotId?: string
}

function PlanEditor({ selectedFarm, effectiveYear, initialTargets, farmFields, allCultures, snapshotId }: PlanEditorProps) {
  const navigate = useNavigate()
  const {
    hardRatio, softRatio, weightAdjacency, weightFactorScore,
    setHardRatio, setSoftRatio, setWeightAdjacency, setWeightFactorScore,
  } = useTargetsStore()
  const [farmCultures, setFarmCultures] = useState(initialTargets)
  const [submitted, setSubmitted] = useState(false)

  const sortedCultures = useMemo(
    () =>
      Object.entries(farmCultures).sort(([, a], [, b]) => {
        // Незаполненные (0 га) — наверх, чтобы только что добавленную культуру
        // было видно сразу и можно было задать ей площадь (иначе она тонет внизу).
        if ((a === 0) !== (b === 0)) return a === 0 ? -1 : 1
        return b - a
      }),
    [farmCultures],
  )
  const totalArea = useMemo(
    () => Object.values(farmCultures).reduce((s, v) => s + v, 0),
    [farmCultures],
  )

  const updateCulture = (culture: string, area: number) =>
    setFarmCultures((prev) => ({ ...prev, [culture]: area }))

  const removeCulture = (culture: string) =>
    setFarmCultures((prev) => {
      const { [culture]: _, ...rest } = prev
      return rest
    })

  // Список доступных культур для добавления (все - уже добавленные)
  const [showAddPicker, setShowAddPicker] = useState(false)
  const cultureToAdd = useMemo(
    () =>
      (allCultures ?? []).filter((c) => !(c in farmCultures)),
    [allCultures, farmCultures],
  )
  const addCulture = (culture: string) => {
    setFarmCultures((prev) => ({ ...prev, [culture]: 0 }))
    setShowAddPicker(false)
  }

  const { data: nonTargetCategories } = useNonTargetCategories()
  const defaultCategory = nonTargetCategories?.[0] ?? 'Пар'

  // field_id -> нецелевая категория. Эти поля выпадают из солвера.
  const [excludedFields, setExcludedFields] = useState<Record<string, string>>({})
  const [fieldSearch, setFieldSearch] = useState('')


  const toggleFieldExcluded = (fieldId: string, on: boolean) =>
    setExcludedFields((prev) => {
      if (on) return { ...prev, [fieldId]: prev[fieldId] ?? defaultCategory }
      const { [fieldId]: _, ...rest } = prev
      return rest
    })
  const setFieldCategory = (fieldId: string, category: string) =>
    setExcludedFields((prev) => ({ ...prev, [fieldId]: category }))

  const filteredFields = useMemo(() => {
    const q = fieldSearch.trim().toLowerCase()
    const list = farmFields ?? []
    if (!q) return list
    return list.filter((f) =>
      [f.field_id, f.subdivision, f.culture]
        .filter(Boolean)
        .some((v) => String(v).toLowerCase().includes(q)),
    )
  }, [farmFields, fieldSearch])

  // Ограничиваем число строк в DOM (большие хозяйства — сотни полей), чтобы не
  // тормозить рендер. Остальное доступно через поиск.
  const MAX_VISIBLE_FIELDS = 200
  const visibleFields = useMemo(
    () => filteredFields.slice(0, MAX_VISIBLE_FIELDS),
    [filteredFields],
  )

  const { run, isRunning, statusMessage } = useOptimizationRun()

  const handleRun = async () => {
    if (!selectedFarm) return
    setSubmitted(true)
    const resultUrl = await run({
      cropTargetsOverride: { [selectedFarm]: farmCultures },
      planningYearOverride: effectiveYear,
      fieldOverridesOverride: excludedFields,
      snapshotId,
    })
    if (resultUrl) navigate(resultUrl)
  }

  return (
    <div className="space-y-6">

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Table */}
        <div className="lg:col-span-2 space-y-3">
          <div className="rounded-xl border border-stone-200 bg-white">
            <div className="max-h-[500px] overflow-y-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-stone-50">
                  <tr>
                    <th className="px-4 py-3 text-left font-semibold text-stone-700">Культура</th>
                    <th className="px-4 py-3 text-right font-semibold text-stone-700">Площадь (га)</th>
                    <th className="w-10"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {sortedCultures.map(([culture, area]) => (
                    <tr key={culture} className="hover:bg-stone-50">
                      <td className="px-4 py-2.5 text-stone-800">{culture}</td>
                      <td className="px-4 py-2.5 text-right">
                        <input
                          type="number"
                          aria-label={`Целевая площадь, ${culture}, га`}
                          value={snapshotId ? area : Math.round(area)}
                          step={snapshotId ? 'any' : 1}
                          onChange={(e) => updateCulture(culture, Number(e.target.value))}
                          min={0}
                          max={100000}
                          className="w-28 rounded-md border border-stone-300 px-2 py-1 text-right text-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
                        />
                      </td>
                      <td className="pr-3">
                        <button
                          onClick={() => removeCulture(culture)}
                          title="Убрать культуру из плана"
                          className="rounded p-1 text-stone-400 hover:bg-red-50 hover:text-red-600"
                        >
                          <X className="h-4 w-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {sortedCultures.length === 0 && (
                    <tr><td colSpan={3} className="p-6 text-center text-stone-400">
                      План пуст — добавьте культуры кнопкой ниже
                    </td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Add culture */}
          {!showAddPicker ? (
            <button
              onClick={() => setShowAddPicker(true)}
              disabled={cultureToAdd.length === 0}
              className="flex items-center gap-2 rounded-lg border border-dashed border-stone-300 bg-white px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50 disabled:opacity-50"
            >
              <Plus className="h-4 w-4" />
              Добавить культуру в план
              {cultureToAdd.length > 0 && (
                <span className="ml-1 text-xs text-stone-400">({cultureToAdd.length} доступно)</span>
              )}
            </button>
          ) : (
            <div className="rounded-lg border border-stone-300 bg-white p-3">
              <div className="mb-2 flex items-center justify-between">
                <span className="text-sm font-medium text-stone-700">Выберите культуру</span>
                <button onClick={() => setShowAddPicker(false)}
                        className="rounded p-1 text-stone-400 hover:bg-stone-100">
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="grid max-h-64 grid-cols-2 gap-1 overflow-y-auto sm:grid-cols-3">
                {cultureToAdd.map((c) => (
                  <button
                    key={c}
                    onClick={() => addCulture(c)}
                    className="rounded-md px-3 py-1.5 text-left text-sm text-stone-700 hover:bg-primary-50 hover:text-primary-700"
                  >
                    {c}
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Исключение полей из планирования */}
          <div className="mt-4 rounded-xl border border-stone-200 bg-white">
            <div className="flex items-center justify-between gap-2 border-b border-stone-100 px-4 py-3">
              <h3 className="text-sm font-semibold text-stone-800">
                Исключить поля из планирования
                {Object.keys(excludedFields).length > 0 && (
                  <span className="ml-2 rounded-full bg-primary-100 px-2 py-0.5 text-xs font-medium text-primary-700">
                    {Object.keys(excludedFields).length}
                  </span>
                )}
              </h3>
            </div>
            <div className="p-3">
              <input
                type="text"
                value={fieldSearch}
                onChange={(e) => setFieldSearch(e.target.value)}
                placeholder="Поиск по номеру поля, подразделению, культуре…"
                className="w-full rounded-lg border border-stone-300 px-3 py-2 text-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
              />
            </div>
            <div className="max-h-80 divide-y divide-stone-100 overflow-y-auto text-sm">
              {visibleFields.map((f) => {
                const excluded = f.field_id in excludedFields
                return (
                  <div key={f.field_id} className="flex items-center gap-3 px-4 py-2 hover:bg-stone-50">
                    <input
                      type="checkbox"
                      aria-label={`Исключить поле ${f.field_id}`}
                      checked={excluded}
                      onChange={(e) => toggleFieldExcluded(f.field_id, e.target.checked)}
                      className="h-4 w-4 flex-shrink-0 accent-primary-600"
                    />
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-stone-800" title={f.field_id}>{f.field_id}</div>
                      {(f.subdivision || f.culture || f.area_ha) && (
                        <div className="truncate text-xs text-stone-400">
                          {[
                            f.subdivision,
                            f.culture,
                            f.area_ha ? `${snapshotId ? f.area_ha : Math.round(f.area_ha)} га` : null,
                          ]
                            .filter(Boolean)
                            .join(' · ')}
                        </div>
                      )}
                    </div>
                    {excluded && (
                      <select
                        value={excludedFields[f.field_id]}
                        onChange={(e) => setFieldCategory(f.field_id, e.target.value)}
                        className="flex-shrink-0 rounded-md border border-stone-300 bg-white px-2 py-1 text-xs focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
                      >
                        {(nonTargetCategories ?? [defaultCategory]).map((c) => (
                          <option key={c} value={c}>{c}</option>
                        ))}
                      </select>
                    )}
                  </div>
                )
              })}
              {filteredFields.length === 0 && (
                <div className="p-6 text-center text-stone-400">
                  {farmFields && farmFields.length > 0
                    ? 'Ничего не найдено'
                    : 'Нет полей для этого хозяйства'}
                </div>
              )}
              {filteredFields.length > visibleFields.length && (
                <div className="px-4 py-2 text-center text-xs text-stone-400">
                  Показаны первые {visibleFields.length} из {filteredFields.length} — уточните поиск
                </div>
              )}
            </div>
            <p className="border-t border-stone-100 px-4 py-2 text-xs text-stone-400">
              Отмеченные поля не участвуют в оптимизации, но попадут в итоговый план
              с выбранной категорией.
            </p>
          </div>
        </div>

        {/* Sidebar */}
        <div className="space-y-4">
          <div className="rounded-xl border border-stone-200 bg-white p-5 space-y-5">
            <h3 className="font-semibold text-stone-800">Параметры оптимизации</h3>

            <div>
              <label className="flex justify-between text-sm text-stone-600">
                <span>Жёсткий минимум</span>
                <span className="font-semibold text-stone-900">{Math.round(hardRatio * 100)}%</span>
              </label>
              <input
                type="range" min={50} max={100} step={5}
                value={hardRatio * 100}
                onChange={(e) => setHardRatio(Number(e.target.value) / 100)}
                className="mt-2 w-full accent-primary-600"
              />
            </div>

            <div>
              <label className="flex justify-between text-sm text-stone-600">
                <span>Мягкий целевой</span>
                <span className="font-semibold text-stone-900">{Math.round(softRatio * 100)}%</span>
              </label>
              <input
                type="range" min={hardRatio * 100} max={100} step={5}
                value={softRatio * 100}
                onChange={(e) => setSoftRatio(Number(e.target.value) / 100)}
                className="mt-2 w-full accent-primary-600"
              />
            </div>

            <div>
              <label className="flex items-center justify-between text-sm text-stone-600">
                <span>Гео-кучность</span>
                <input
                  type="checkbox"
                  checked={weightAdjacency > 0}
                  onChange={(e) => setWeightAdjacency(e.target.checked ? 2 : 0)}
                  className="h-4 w-4 accent-primary-600"
                />
              </label>
            </div>

            <div>
              <label className="flex justify-between text-sm text-stone-600">
                <span title="Вес балла факторов формирования СПП в целевой функции. 0 — балл только показывается, но на план не влияет.">
                  Балл факторов СПП
                </span>
                <span className="font-semibold text-stone-900">{snapshotId ? 0 : weightFactorScore}</span>
              </label>
              <input
                type="range" min={0} max={9} step={1}
                value={snapshotId ? 0 : weightFactorScore}
                disabled={!!snapshotId}
                onChange={(e) => setWeightFactorScore(Number(e.target.value))}
                className="mt-2 w-full accent-primary-600"
              />
              <p className="mt-1 text-xs text-stone-400">
                {snapshotId ? 'Снимок ERP не содержит реестра факторов СПП.' : 'Выше 9 балл начинает перевешивать ошибки севооборота'}
              </p>
            </div>
          </div>

          <MetricCard title="Хозяйство" value={selectedFarm || '—'} />
          <MetricCard title="Культур в плане" value={sortedCultures.length} />
          <MetricCard
            title="Общая площадь, га"
            value={totalArea.toLocaleString('ru-RU', { maximumFractionDigits: 0 })}
          />

          <button
            onClick={handleRun}
            disabled={isRunning || !selectedFarm}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-primary-600 px-6 py-3 text-base font-semibold text-white shadow-sm hover:bg-primary-700 disabled:opacity-50"
          >
            {isRunning ? (
              <>
                <div className="h-5 w-5 animate-spin rounded-full border-2 border-white/30 border-t-white" />
                Оптимизация...
              </>
            ) : (
              <>
                <Play className="h-5 w-5" />
                Запустить
              </>
            )}
          </button>
          {submitted && statusMessage && (
            <p className={'text-xs ' + (statusMessage.startsWith('Ошибка') ? 'text-red-600' : 'text-stone-500')}>
              {statusMessage}
            </p>
          )}

          <button
            onClick={() => setFarmCultures(initialTargets)}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-stone-300 bg-white px-4 py-2.5 text-sm font-medium text-stone-700 hover:bg-stone-50"
          >
            <RotateCcw className="h-4 w-4" />
            Сбросить к исходным
          </button>
        </div>
      </div>
    </div>
  )
}
