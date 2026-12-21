import { Button } from '@/components/ui/button'
import { LoaderCircle } from 'lucide-react'
import { Input } from '@/components/ui/input'
import { useState } from 'react'
import { useForm } from 'react-hook-form'

import { FailureNotice } from '@/components/shared/Feedback'
import { repositoryRoute, type Route } from '@/app/navigation'
import { createRepository } from '@/features/projects/projectClient'
import { ProgressBar } from '@/features/projects/components/JobProgress'

// 新建项目表单只有一个字段：公开仓库 URL；使用 react-hook-form 管理校验值与提交中状态。
interface NewProjectValues { url: string }

/** 新建项目的表单本体：放在对话框里，避免为一个字段单开一整页。 */
export function NewProjectForm({ navigate, onCancel }: { navigate: (route: Route, replace?: boolean) => void; onCancel?: () => void }) {
  // error 保存提交失败原因（服务端校验、网络异常等），交给 FailureNotice 展示。
  const [error, setError] = useState<unknown>(null)
  // register 绑定输入框并注册校验；errors.url 是前端格式校验结果；
  // isSubmitting 在 handleSubmit 执行异步提交期间为 true，用于禁用按钮并显示进度条。
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<NewProjectValues>({ defaultValues: { url: '' } })

  // 提交流程：校验通过后调用 createRepository 登记项目；
  // 成功用 replace 进入项目详情页，失败则把异常交给表单展示。
  const submit = handleSubmit(async values => {
    // 每次提交先清掉上一次的错误提示。
    setError(null)
    try {
      // 表单负责去掉首尾空格；请求层还会再次 trim，并以 autoUpdate:false 创建（不自动订阅分支提醒）。
      const result = await createRepository(values.url.trim())
      // replace 导航：避免用户点浏览器“返回”时又回到已经提交过的新建弹窗地址。
      navigate(repositoryRoute(result.repository.repositoryId), true)
    } catch (failure) {
      // 保留原始异常对象，FailureNotice 会解析出服务端返回的可读文案。
      setError(failure)
    }
  })

  // 前端只做最低限度的格式校验：地址必须以 http(s):// 开头；
  // 仓库是否真实存在、是否公开可访问由服务端校验，失败信息通过 error 显示。
  // 渲染：仓库地址输入框、字段校验错误、提交失败提示、提交中进度条与操作按钮。
  return <form className="grid gap-3" onSubmit={submit}>
    <label className="grid gap-1.5"><span className="text-xs font-medium text-foreground-2">仓库地址</span><Input aria-label="仓库地址" autoComplete="off" placeholder="https://github.com/owner/repository" {...register('url', { validate: value => /^https?:\/\//i.test(value.trim()) || '请填写公开仓库的 HTTP(S) 地址，例如 https://github.com/owner/repository。' })}/></label>
    {errors.url ? <p className="text-xs text-rose" role="alert">{errors.url.message}</p> : null}
    {error ? <FailureNotice error={error}/> : null}
    {isSubmitting ? <ProgressBar value={null} state="queued" label="正在建立项目"/> : null}
    <div className="flex flex-wrap justify-end gap-2">
      {onCancel ? <Button type="button" onClick={onCancel} variant="outline">取消</Button> : null}
      <Button type="submit" variant='default' disabled={Boolean(isSubmitting)}>{isSubmitting ? <LoaderCircle className="animate-spin" aria-hidden="true"/> : undefined}{isSubmitting ? '正在建立…' : '建立项目'}</Button>
    </div>
  </form>
}
