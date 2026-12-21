import { render, screen, waitFor, within } from '@/lib/test-utils'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { PRBatchLauncher } from '@/features/projects/components/PRBatchLauncher'
import { languageModelChoices, overview, PROJECT, response } from '@/features/projects/projectActivity.fixture'

afterEach(() => vi.restoreAllMocks())

function installFetch(options: { overviewError?: boolean } = {}) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (path) => {
    const url = new URL(String(path), 'http://localhost')
    if (url.pathname === '/api/v1/repository-models') return response({ models: languageModelChoices })
    if (url.pathname.endsWith('/pull-requests/count')) return response({ count: 5 })
    if (url.pathname.endsWith('/overview')) {
      if (options.overviewError) return response({ error: { code: 'UPSTREAM', message: '仓库概览暂不可用', requestId: 'r' } }, 503)
      return response(overview())
    }
    throw new Error(`未处理的请求：${url.pathname}`)
  })
}

it('defaults a Java repository to Java JITLine when the previous batch model is incompatible', async () => {
  installFetch()
  render(<PRBatchLauncher repositoryId={PROJECT} modelId="jitline-multi" onStarted={vi.fn()}/>)
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: '批量分析 PR' }))
  const dialog = await screen.findByRole('dialog', { name: '批量分析 PR' })
  expect(await within(dialog).findByText(
    '原批次模型「JITLine · 多语言试用」不支持当前仓库语言 Java，已推荐「JITLine · Java 试用」',
  )).toBeVisible()
  const select = within(dialog).getByRole('combobox', { name: '批量分析模型' })
  expect(select).toHaveTextContent('JITLine · Java 试用')
  expect(dialog).toHaveTextContent('支持语言：Java · 提交分 + 行级排序 · LIME 词元贡献')
  expect(within(dialog).getByText(
    '分析后可在 PR 中查看行级排序；AI 修复建议需在个人中心接入 DeepSeek 并在文件 Diff 中生成。',
  )).toBeVisible()

  await user.click(select)
  expect(await screen.findByRole('option', { name: /JITLine · Java 试用/ })).toBeVisible()
  expect(screen.getAllByRole('option').some(option => option.textContent?.includes('JITLine · 多语言试用'))).toBe(false)
  await user.keyboard('{Escape}')

  await user.click(within(dialog).getByRole('button', { name: /显示全部模型（6）/ }))
  await user.click(select)
  const incompatible = await screen.findByRole('option', { name: /JITLine · 多语言试用/ })
  expect(incompatible).toHaveAttribute('aria-disabled', 'true')
  expect(incompatible).toHaveTextContent('六语言（不含 Java）')
  expect(incompatible).toHaveTextContent('提交分 + 行级排序 · LIME 词元贡献')
  expect(incompatible).toHaveTextContent('不支持当前仓库语言 Java')
  const javaLine = screen.getByRole('option', { name: /JITLine · Java 试用/ })
  expect(javaLine).not.toHaveAttribute('aria-disabled', 'true')
  expect(javaLine).toHaveTextContent('提交分 + 行级排序 · LIME 词元贡献')
  const smart = screen.getByRole('option', { name: /JIT-Smart · 跨语言试用/ })
  expect(smart).toHaveTextContent('七语言（含 Java）')
  expect(smart).toHaveTextContent('提交分 + 行级排序 · HAN 行分类分')
  const fine = screen.getByRole('option', { name: /JIT-Fine · 跨语言试用/ })
  expect(fine).toHaveTextContent('七语言（含 Java）')
  expect(fine).toHaveTextContent('提交分 + 注意力行排序 · CLS 注意力')
})

it('defaults to the top compatible line model when no previous model is passed', async () => {
  installFetch()
  render(<PRBatchLauncher repositoryId={PROJECT} onStarted={vi.fn()}/>)
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: '批量分析 PR' }))
  const dialog = await screen.findByRole('dialog', { name: '批量分析 PR' })
  const select = await within(dialog).findByRole('combobox', { name: '批量分析模型' })
  await waitFor(() => expect(select).toHaveTextContent('JITLine · Java 试用'))
  expect(within(dialog).queryByText(/原批次模型/)).not.toBeInTheDocument()
})

it('treats an unavailable repository overview as unknown language without blocking the batch dialog', async () => {
  installFetch({ overviewError: true })
  render(<PRBatchLauncher repositoryId={PROJECT} modelId="jitline-multi" onStarted={vi.fn()}/>)
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: '批量分析 PR' }))
  const dialog = await screen.findByRole('dialog', { name: '批量分析 PR' })
  const select = await within(dialog).findByRole('combobox', { name: '批量分析模型' })
  await waitFor(() => expect(select).toHaveTextContent('JITLine · 多语言试用'))
  expect(within(dialog).queryByRole('alert')).not.toBeInTheDocument()
  expect(within(dialog).queryByText(/不支持当前仓库语言/)).not.toBeInTheDocument()
  expect(within(dialog).getByText(/支持语言：C、C\+\+、Go、JavaScript、Python、TypeScript/)).toBeVisible()
})
