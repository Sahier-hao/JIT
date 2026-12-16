import { lazy, Suspense, type ReactNode } from 'react'

const QueryProvider = lazy(() => import('@/app/QueryProvider').then(module => ({ default: module.QueryProvider })))

/** 延迟加载查询上下文；仅在子组件需要查询钩子时挂载。 */
export function WithQuery({ children, fallback = null }: { children: ReactNode; fallback?: ReactNode }) {
  return <Suspense fallback={fallback}><QueryProvider>{children}</QueryProvider></Suspense>
}
