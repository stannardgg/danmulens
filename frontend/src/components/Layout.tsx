import React, { useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import {
  Activity,
  ChevronDown,
  FolderArchive,
  KeyRound,
  Settings,
  SlidersHorizontal,
  Sparkles,
} from 'lucide-react'
import { useLlm } from '../hooks/useLlmContext'
import { QuickLlmDrawer } from './QuickLlmDrawer'

const NAV_ITEMS = [
  { to: '/', label: '工作台', icon: Activity },
  { to: '/library', label: '资源库', icon: FolderArchive },
  { to: '/filters', label: '过滤规则', icon: SlidersHorizontal },
  { to: '/settings', label: 'LLM 与设置', icon: Settings },
]

export function Layout({ children }: { children: React.ReactNode }) {
  const { pathname } = useLocation()
  const { profiles, defaultProfile, openQuickDrawer, setDefaultProfile } = useLlm()
  const [menuOpen, setMenuOpen] = useState(false)

  return (
    <div className="min-h-screen flex flex-col bg-[#F8FAFC] text-[#0F172A]">
      <header className="sticky top-0 z-30 h-14 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-full max-w-[1440px] items-center justify-between px-4 sm:px-6">
          <div className="flex items-center gap-6">
            <Link to="/" className="flex items-center gap-2.5 focus:outline-none">
              <span className="flex h-8 w-8 items-center justify-center rounded-md bg-slate-900 text-sky-400">
                <svg viewBox="0 0 24 24" className="h-4.5 w-4.5" fill="none" stroke="currentColor" strokeWidth="2.2">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M3 12h3l2.5-6 4 12 2.5-6H21" />
                </svg>
              </span>
              <div className="leading-tight">
                <span className="text-[15px] font-semibold tracking-tight text-slate-900">DanmuLens</span>
                <span className="hidden sm:inline-block ml-2 text-xs text-slate-400 font-normal">
                  弹幕视界
                </span>
              </div>
            </Link>

            <nav aria-label="主导航" className="flex items-center gap-1">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon
                const active =
                  item.to === '/'
                    ? pathname === '/' || pathname.startsWith('/tasks/')
                    : pathname.startsWith(item.to)
                return (
                  <Link
                    key={item.to}
                    to={item.to}
                    className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                      active
                        ? 'bg-sky-50 text-sky-700'
                        : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span className="hidden md:inline">{item.label}</span>
                  </Link>
                )
              })}
            </nav>
          </div>

          <div className="relative">
            {defaultProfile ? (
              <div>
                <button
                  type="button"
                  onClick={() => setMenuOpen((v) => !v)}
                  className="inline-flex items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                >
                  <Sparkles className="h-3.5 w-3.5 text-sky-600" />
                  <span className="max-w-[140px] truncate">{defaultProfile.name}</span>
                  <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
                </button>
                {menuOpen && (
                  <>
                    <div className="fixed inset-0 z-10" onClick={() => setMenuOpen(false)} />
                    <div className="absolute right-0 z-20 mt-1.5 w-64 rounded-lg border border-slate-200 bg-white py-1.5 shadow-lg">
                      <div className="px-3 py-1.5 text-xs font-medium text-slate-500 border-b border-slate-100">
                        切换默认总结模型
                      </div>
                      {profiles.map((p) => (
                        <button
                          key={p.id}
                          type="button"
                          onClick={async () => {
                            setMenuOpen(false)
                            if (!p.is_default) await setDefaultProfile(p)
                          }}
                          className="flex w-full items-center justify-between px-3 py-2 text-left text-xs hover:bg-slate-50"
                        >
                          <div className="min-w-0">
                            <div className="font-medium text-slate-800 truncate">{p.name}</div>
                            <div className="font-mono-code text-[11px] text-slate-400 truncate">{p.model_name}</div>
                          </div>
                          {p.id === defaultProfile.id && (
                            <span className="rounded bg-sky-50 px-1.5 py-0.5 text-[11px] font-medium text-sky-700">
                              默认
                            </span>
                          )}
                        </button>
                      ))}
                      <div className="mt-1 border-t border-slate-100 pt-1 px-2 flex gap-1">
                        <button
                          type="button"
                          onClick={() => {
                            setMenuOpen(false)
                            openQuickDrawer()
                          }}
                          className="flex-1 rounded-md px-2 py-1.5 text-xs font-medium text-sky-700 hover:bg-sky-50 text-center"
                        >
                          + 快速添加模型
                        </button>
                        <Link
                          to="/settings"
                          onClick={() => setMenuOpen(false)}
                          className="flex-1 rounded-md px-2 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 text-center"
                        >
                          全部设置
                        </Link>
                      </div>
                    </div>
                  </>
                )}
              </div>
            ) : (
              <button
                type="button"
                onClick={openQuickDrawer}
                className="inline-flex items-center gap-1.5 rounded-md border border-sky-200 bg-sky-50 px-3 py-1.5 text-xs font-medium text-sky-700 hover:bg-sky-100"
              >
                <KeyRound className="h-3.5 w-3.5" />
                配置 AI 模型
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 sm:px-6">
        {children}
      </main>

      <QuickLlmDrawer />
    </div>
  )
}
