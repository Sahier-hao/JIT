import { createContext, useContext, type ComponentProps, type ReactNode } from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

/**
 * 轻量选项卡：保持 role=tab/tablist/tabpanel、data-state 与既有视觉类名，
 * 不引入 Radix 选项卡运行时，减少登录页、数据页与预测页的首屏脚本体积。
 */
interface TabsContextValue {
  value: string
  onValueChange?: (value: string) => void
}

const TabsContext = createContext<TabsContextValue | null>(null)

function useTabsContext(): TabsContextValue {
  const context = useContext(TabsContext)
  if (!context) throw new Error('选项卡组件必须在 Tabs 内使用')
  return context
}

function Tabs({ className, value, onValueChange, children, ...props }: Omit<ComponentProps<'div'>, 'defaultValue'> & {
  value: string
  onValueChange?: (value: string) => void
  children?: ReactNode
}) {
  return <TabsContext.Provider value={{ value, onValueChange }}>
    <div data-slot="tabs" data-orientation="horizontal" className={cn('group/tabs flex flex-col gap-2', className)} {...props}>{children}</div>
  </TabsContext.Provider>
}

const tabsListVariants = cva(
  'group/tabs-list inline-flex w-fit items-center justify-center rounded-lg p-[3px] text-muted-foreground group-data-[orientation=horizontal]/tabs:h-9 group-data-[variant=line]:rounded-none',
  {
    variants: {
      variant: {
        default: 'bg-muted',
        line: 'gap-1 bg-transparent',
      },
    },
    defaultVariants: { variant: 'default' },
  },
)

function TabsList({ className, variant = 'default', ...props }: ComponentProps<'div'> & VariantProps<typeof tabsListVariants>) {
  return <div role="tablist" data-slot="tabs-list" data-variant={variant} className={cn(tabsListVariants({ variant }), className)} {...props}/>
}

function TabsTrigger({ className, value, onClick, children, ...props }: ComponentProps<'button'> & { value: string }) {
  const context = useTabsContext()
  const active = context.value === value
  return <button
    type="button"
    role="tab"
    id={`tab-${value}`}
    aria-selected={active}
    aria-controls={`panel-${value}`}
    data-slot="tabs-trigger"
    data-state={active ? 'active' : 'inactive'}
    data-value={value}
    tabIndex={active ? 0 : -1}
    className={cn(
      'relative inline-flex h-[calc(100%-1px)] flex-1 items-center justify-center gap-1.5 rounded-md border border-transparent px-2 py-1 text-sm font-medium whitespace-nowrap text-foreground/60 transition-all hover:text-foreground focus-visible:border-ring focus-visible:outline-1 focus-visible:outline-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:pointer-events-none disabled:opacity-50 group-data-[variant=default]/tabs-list:data-[state=active]:shadow-sm group-data-[variant=line]/tabs-list:data-[state=active]:shadow-none dark:text-muted-foreground dark:hover:text-foreground [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*=size-])]:size-4',
      'group-data-[variant=line]/tabs-list:bg-transparent group-data-[variant=line]/tabs-list:data-[state=active]:bg-transparent dark:group-data-[variant=line]/tabs-list:data-[state=active]:border-transparent dark:group-data-[variant=line]/tabs-list:data-[state=active]:bg-transparent',
      'data-[state=active]:bg-background data-[state=active]:text-foreground dark:data-[state=active]:border-input dark:data-[state=active]:bg-input/30 dark:data-[state=active]:text-foreground',
      'after:absolute after:bg-foreground after:opacity-0 after:transition-opacity group-data-[orientation=horizontal]/tabs:after:inset-x-0 group-data-[orientation=horizontal]/tabs:after:bottom-[-5px] group-data-[orientation=horizontal]/tabs:after:h-0.5 group-data-[variant=line]/tabs-list:data-[state=active]:after:opacity-100',
      className,
    )}
    {...props}
    onClick={event => { onClick?.(event); if (!event.defaultPrevented) context.onValueChange?.(value) }}
  >{children}</button>
}

function TabsContent({ className, value, children, ...props }: ComponentProps<'div'> & { value: string }) {
  const context = useTabsContext()
  if (context.value !== value) return null
  return <div
    role="tabpanel"
    id={`panel-${value}`}
    aria-labelledby={`tab-${value}`}
    data-slot="tabs-content"
    data-state="active"
    className={cn('flex-1 outline-none', className)}
    {...props}
  >{children}</div>
}

export { Tabs, TabsList, TabsTrigger, TabsContent, tabsListVariants }
