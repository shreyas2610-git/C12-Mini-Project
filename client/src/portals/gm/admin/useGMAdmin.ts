import { useState, useEffect, useCallback } from 'react'
import {
  AdminArea,
  AdminCategory,
  AdminFlat,
  AdminParametersResponse,
  AdminTower,
  AdminTrade,
  AdminUser,
  AdminVendor,
  AdminZone,
  adminApi,
} from '../../../api/endpoints/gm'

export type AdminSubTab = 'users' | 'vendors' | 'categories' | 'parameters' | 'locations'

export function toggleInList(list: number[], id: number): number[] {
  return list.includes(id) ? list.filter((x) => x !== id) : [...list, id]
}

export function useGMAdmin(onMasterDataChange?: () => void) {
  const [subTab, setSubTab] = useState<AdminSubTab>('users')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)

  const [users, setUsers] = useState<AdminUser[]>([])
  const [zones, setZones] = useState<AdminZone[]>([])
  const [towers, setTowers] = useState<AdminTower[]>([])
  const [flats, setFlats] = useState<AdminFlat[]>([])
  const [areas, setAreas] = useState<AdminArea[]>([])
  const [categories, setCategories] = useState<AdminCategory[]>([])
  const [trades, setTrades] = useState<AdminTrade[]>([])
  const [vendors, setVendors] = useState<AdminVendor[]>([])
  const [paramData, setParamData] = useState<AdminParametersResponse>({ parameters: [], overrides: [] })
  const [paramDrafts, setParamDrafts] = useState<Record<string, string>>({})

  function notify(msg: string) {
    setToast(msg)
    setError(null)
    setTimeout(() => setToast(null), 4000)
  }

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [u, z, tw, fl, ar, ca, tr, ve, pa] = await Promise.all([
        adminApi.listUsers(),
        adminApi.listZones(),
        adminApi.listTowers(),
        adminApi.listFlats(),
        adminApi.listAreas(),
        adminApi.listCategories(),
        adminApi.listTrades(),
        adminApi.listVendors(),
        adminApi.listParameters(),
      ])
      setUsers(u)
      setZones(z)
      setTowers(tw)
      setFlats(fl)
      setAreas(ar)
      setCategories(ca)
      setTrades(tr)
      setVendors(ve)
      setParamData(pa)
      const drafts: Record<string, string> = {}
      pa.parameters.forEach((p) => { drafts[p.param_key] = p.param_value })
      setParamDrafts(drafts)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load admin configuration.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  async function exec(fn: () => Promise<unknown>, successMsg: string) {
    setError(null)
    try {
      await fn()
      notify(successMsg)
      await loadAll()
      onMasterDataChange?.()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Operation failed.')
    }
  }

  return {
    subTab,
    setSubTab,
    loading,
    error,
    setError,
    toast,
    users,
    zones,
    towers,
    flats,
    areas,
    categories,
    trades,
    vendors,
    paramData,
    paramDrafts,
    setParamDrafts,
    loadAll,
    exec,
  }
}
