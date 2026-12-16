import { useState } from 'react'
import {
  AdminArea,
  AdminFlat,
  AdminTower,
  AdminTrade,
  AdminUser,
  AdminZone,
  adminApi,
} from '../../../api/endpoints/gm'

interface AdminLocationsTradesTabProps {
  users: AdminUser[]
  zones: AdminZone[]
  towers: AdminTower[]
  flats: AdminFlat[]
  areas: AdminArea[]
  trades: AdminTrade[]
  onError: (msg: string) => void
  onExec: (fn: () => Promise<unknown>, successMsg: string) => Promise<void>
}

export function AdminLocationsTradesTab({
  users,
  zones,
  towers,
  flats,
  areas,
  trades,
  onError,
  onExec,
}: AdminLocationsTradesTabProps) {
  const [zoneName, setZoneName] = useState('')
  const [zoneZmId, setZoneZmId] = useState('')
  const [towerName, setTowerName] = useState('')
  const [towerZoneId, setTowerZoneId] = useState('')
  const [flatTowerId, setFlatTowerId] = useState('')
  const [flatNumber, setFlatNumber] = useState('')
  const [areaName, setAreaName] = useState('')
  const [areaZoneId, setAreaZoneId] = useState('')
  const [tradeName, setTradeName] = useState('')

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 text-xs">
      {/* Zones */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
        <h3 className="text-sm font-bold text-slate-900">Zones ({zones.length})</h3>
        <div className="flex gap-2">
          <input value={zoneName} onChange={(e) => setZoneName(e.target.value)} placeholder="Zone name" className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5" />
          <select value={zoneZmId} onChange={(e) => setZoneZmId(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5">
            <option value="">ZM (optional)</option>
            {users.filter((u) => u.role === 'ZM').map((u) => (
              <option key={u.user_id} value={u.user_id}>
                {u.full_name}{u.managed_zone_name ? ` (currently ${u.managed_zone_name})` : ''}
              </option>
            ))}
          </select>
          <button
            onClick={() => onExec(async () => {
              await adminApi.createZone({ name: zoneName, zm_user_id: zoneZmId ? Number(zoneZmId) : null })
              setZoneName('')
              setZoneZmId('')
            }, 'Zone added.')}
            className="rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white"
          >
            Add
          </button>
        </div>
        <div className="space-y-1.5">
          {zones.map((z) => (
            <div key={z.zone_id} className="flex items-center justify-between gap-2 rounded-lg bg-slate-50 px-3 py-2">
              <div>
                <span className="font-semibold text-slate-800">{z.name}</span>
                <span className="ml-2 text-slate-400">({z.tower_count} towers, {z.area_count} areas)</span>
              </div>
              <select
                aria-label={`Zone Manager for ${z.name}`}
                value={z.zm_user_id ? String(z.zm_user_id) : ''}
                onChange={(e) => {
                  const nextVal = e.target.value
                  onExec(
                    () => adminApi.updateZone(z.zone_id, { zm_user_id: nextVal ? Number(nextVal) : null }),
                    nextVal ? `Zone Manager updated for ${z.name}.` : `Zone Manager unassigned from ${z.name}.`
                  )
                }}
                className={`rounded border px-2 py-1 text-xs ${
                  z.zm_user_id
                    ? 'border-slate-200 bg-white text-slate-700'
                    : 'border-amber-300 bg-amber-50 text-amber-800'
                }`}
              >
                <option value="">No ZM (Unassigned)</option>
                {users.filter((u) => u.role === 'ZM').map((u) => (
                  <option key={u.user_id} value={u.user_id}>
                    {u.full_name}{!u.is_active ? ' [Inactive]' : ''}{u.managed_zone_id && u.managed_zone_id !== z.zone_id ? ` (moves from ${u.managed_zone_name})` : ''}
                  </option>
                ))}
              </select>
            </div>
          ))}
        </div>
      </div>

      {/* Towers */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
        <h3 className="text-sm font-bold text-slate-900">Towers ({towers.length})</h3>
        <div className="flex gap-2">
          <input value={towerName} onChange={(e) => setTowerName(e.target.value)} placeholder="Tower name" className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5" />
          <select value={towerZoneId} onChange={(e) => setTowerZoneId(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5">
            <option value="">Select Zone *</option>
            {zones.map((z) => <option key={z.zone_id} value={z.zone_id}>{z.name}</option>)}
          </select>
          <button
            onClick={() => {
              if (!towerZoneId) { onError('Select a zone for tower.'); return }
              onExec(async () => { await adminApi.createTower({ name: towerName, zone_id: Number(towerZoneId) }); setTowerName('') }, 'Tower added.')
            }}
            className="rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white"
          >
            Add
          </button>
        </div>
        <div className="space-y-1.5 max-h-48 overflow-y-auto">
          {towers.map((t) => (
            <div key={t.tower_id} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
              <span className="font-semibold text-slate-800">{t.name}</span>
              <span className="text-slate-500">{t.zone_name} · {t.flat_count} flats</span>
            </div>
          ))}
        </div>
      </div>

      {/* Flats */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
        <h3 className="text-sm font-bold text-slate-900">Flats ({flats.length})</h3>
        <div className="flex gap-2">
          <select value={flatTowerId} onChange={(e) => setFlatTowerId(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5">
            <option value="">Select Tower *</option>
            {towers.map((t) => <option key={t.tower_id} value={t.tower_id}>{t.name}</option>)}
          </select>
          <input value={flatNumber} onChange={(e) => setFlatNumber(e.target.value)} placeholder="Flat # (e.g. 901)" className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5" />
          <button
            onClick={() => {
              if (!flatTowerId) { onError('Select a tower.'); return }
              onExec(async () => { await adminApi.createFlat({ tower_id: Number(flatTowerId), flat_number: flatNumber }); setFlatNumber('') }, 'Flat added.')
            }}
            className="rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white"
          >
            Add
          </button>
        </div>
        <div className="space-y-1 max-h-48 overflow-y-auto">
          {flats.map((f) => (
            <div key={f.flat_id} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-1.5">
              <span className="font-semibold text-slate-800">{f.tower_name} — Flat {f.flat_number}</span>
              <span className="text-slate-500">{f.zone_name}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Common Areas & Trades */}
      <div className="space-y-5">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
          <h3 className="text-sm font-bold text-slate-900">Common Areas ({areas.length})</h3>
          <div className="flex gap-2">
            <input value={areaName} onChange={(e) => setAreaName(e.target.value)} placeholder="Common area name" className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5" />
            <select value={areaZoneId} onChange={(e) => setAreaZoneId(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5">
              <option value="">Zone *</option>
              {zones.map((z) => <option key={z.zone_id} value={z.zone_id}>{z.name}</option>)}
            </select>
            <button
              onClick={() => {
                if (!areaZoneId) { onError('Select zone.'); return }
                onExec(async () => { await adminApi.createArea({ name: areaName, zone_id: Number(areaZoneId) }); setAreaName('') }, 'Common area added.')
              }}
              className="rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white"
            >
              Add
            </button>
          </div>
          <div className="space-y-1 max-h-36 overflow-y-auto">
            {areas.map((a) => (
              <div key={a.common_area_id} className="flex justify-between rounded-lg bg-slate-50 px-3 py-1.5">
                <span className="font-semibold text-slate-800">{a.name}</span>
                <span className="text-slate-500">{a.zone_name}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
          <h3 className="text-sm font-bold text-slate-900">Trades ({trades.length})</h3>
          <div className="flex gap-2">
            <input value={tradeName} onChange={(e) => setTradeName(e.target.value)} placeholder="New trade name" className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5" />
            <button
              onClick={() => onExec(async () => { await adminApi.createTrade({ name: tradeName }); setTradeName('') }, 'Trade added.')}
              className="rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white"
            >
              Add
            </button>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {trades.map((t) => (
              <span key={t.trade_id} className="rounded-lg bg-slate-100 px-2.5 py-1 font-medium text-slate-700">
                {t.name} ({t.vendor_count})
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
