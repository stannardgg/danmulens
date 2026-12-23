import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api } from '../api/client'
import type { LlmProfile, LlmProviderPreset } from '../api/types'

interface LlmContextValue {
  profiles: LlmProfile[]
  providers: LlmProviderPreset[]
  defaultProfile: LlmProfile | null
  loading: boolean
  drawerOpen: boolean
  openQuickDrawer: () => void
  closeQuickDrawer: () => void
  refreshProfiles: () => Promise<void>
  setDefaultProfile: (profile: LlmProfile) => Promise<void>
}

const LlmContext = createContext<LlmContextValue | null>(null)

export function LlmProvider({ children }: { children: React.ReactNode }) {
  const [profiles, setProfiles] = useState<LlmProfile[]>([])
  const [providers, setProviders] = useState<LlmProviderPreset[]>([])
  const [loading, setLoading] = useState(true)
  const [drawerOpen, setDrawerOpen] = useState(false)

  const refreshProfiles = useCallback(async () => {
    try {
      const [pList, catalog] = await Promise.all([
        api.listLlmProfiles(),
        api.getProviderCatalog(),
      ])
      setProfiles(pList)
      setProviders(catalog)
    } catch {
      // handled gracefully when backend is starting
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    refreshProfiles()
  }, [refreshProfiles])

  const defaultProfile = profiles.find((p) => p.is_default) || profiles[0] || null

  const setDefaultProfile = useCallback(
    async (profile: LlmProfile) => {
      await api.updateLlmProfile(profile.id, {
        name: profile.name,
        provider: profile.provider,
        provider_preset: profile.provider_preset,
        base_url: profile.base_url,
        model_name: profile.model_name,
        context_window: profile.context_window,
        supports_multimodal: profile.supports_multimodal,
        default_params_json: profile.default_params_json,
        is_default: true,
      })
      await refreshProfiles()
    },
    [refreshProfiles]
  )

  return (
    <LlmContext.Provider
      value={{
        profiles,
        providers,
        defaultProfile,
        loading,
        drawerOpen,
        openQuickDrawer: () => setDrawerOpen(true),
        closeQuickDrawer: () => setDrawerOpen(false),
        refreshProfiles,
        setDefaultProfile,
      }}
    >
      {children}
    </LlmContext.Provider>
  )
}

export function useLlm() {
  const ctx = useContext(LlmContext)
  if (!ctx) throw new Error('useLlm must be used inside LlmProvider')
  return ctx
}
