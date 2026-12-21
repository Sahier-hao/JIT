// ───────────────────────────────────────────────────────────────────────────
// 文件职责：向整个 PR 审查工作区提供“当前登录/核验状态”的 React Context，
// 并集中定义写权限口径（requireAccount / canWriteReview）。
// 实际状态由 App.tsx 的 useUserSession 与 WorkspaceRoutes 组装：
// WorkspaceRoutes 以 session.username 作为 account、verifying 标志作为 status 的组成部分，
// 再通过 <ReviewAccountProvider value={accountValue}> 下发。
//
// 状态含义：
// - 'verifying'：启动或跨标签页/窗口重新获得焦点时正在向服务端核验会话；
//   此时可能仍保留上一次已确认的 account（旧页面可继续编辑旧账户草稿，见 canWriteReview 注释）；
// - 'authenticated'：已确认的登录账户；
// - 'anonymous' / 'failed'：未登录或会话核验失败；
// - generation：每次核验完成递增，用于 React Query key 和组件派生，确保身份变化后不沿用旧缓存。
//
// 账户切换与隔离：
// WorkspaceRoutes 把 account 作为 <ReviewAccountProvider key={account}> 的 key；
// 一旦核验确认账户从 A 变为 B（或登录/登出），整棵工作区子树会卸载并以新账户重新挂载，
// 避免上一个账户的页面状态（草稿、选中项、异步回调）直接显示在新账户下。
// 重新核验期间 account 仍是旧值，旧组件不会卸载；发起编辑时捕获的账户决定写入目标。
// ───────────────────────────────────────────────────────────────────────────
import { createContext, useContext, type ReactNode } from 'react'

// ReviewAccountStatus 是给审查/项目页面看的身份状态（比服务端原始 status 多出 verifying）。
export type ReviewAccountStatus = 'verifying' | 'authenticated' | 'anonymous' | 'failed'

// ReviewAccountValue 是 Context 值：status 当前状态、account 当前（或核验中保留的）用户名、
// generation 每轮会话核验的递增代次。
export interface ReviewAccountValue {
  status: ReviewAccountStatus
  account: string | null
  generation: number
}

// 默认值模拟“仍在核验且无账户”，防止未包裹 Provider 的组件误以为已登录。
const DEFAULT: ReviewAccountValue = { status: 'verifying', account: null, generation: 0 }
const ReviewAccountContext = createContext<ReviewAccountValue>(DEFAULT)

// ReviewAccountProvider 是标准 Context Provider 包装；key 由外层 WorkspaceRoutes 设置为 account，
// 使账户切换时整个子树重新挂载。
export function ReviewAccountProvider({ value, children }: { value: ReviewAccountValue; children: ReactNode }) {
  return <ReviewAccountContext.Provider value={value}>{children}</ReviewAccountContext.Provider>
}

// useReviewAccount 读取当前账户上下文；未提供 Provider 时得到 DEFAULT（verifying/null）。
export function useReviewAccount(): ReviewAccountValue {
  return useContext(ReviewAccountContext)
}

// requireAccount 用于必须“身份已明确确认”的操作（例如创建/打开/恢复个人工作单、保存 AI 建议草稿）：
// 只有 status === 'authenticated' 且 account 非空才返回用户名；verifying 期间也会拒绝，
// 防止在身份尚未最终确认时把草稿写进不确定的账户命名空间。
export function requireAccount(value: ReviewAccountValue): string {
  if (value.status !== 'authenticated' || !value.account) throw new Error('登录身份尚未确认，不能读取或写入个人工作单')
  return value.account
}

// canWriteReview 判断当前是否允许写个人工作单草稿：
// 需要 account 非空，且状态为 authenticated 或 verifying。
// 重新核验期间仍允许写入“上一次已确认的账户”命名空间；写目标由发起编辑时捕获的账户决定，
// 若核验发现身份变化，WorkspaceRoutes 会按新账户重挂载组件，迟到写入不会落到新账户。
export function canWriteReview(value: ReviewAccountValue): boolean {
  // 重新核验期间仍允许写入“上一次已确认的账户”命名空间；写目标由发起编辑时捕获的账户决定，
  // 若核验发现身份变化，组件按新账户重挂载，迟到写入不会落到新账户。
  return Boolean(value.account)
    && (value.status === 'authenticated' || value.status === 'verifying')
}
