/** 共享的 React Query 键；列表键与详情键集中维护在一处。 */
export const queryKeys = {
  repositories: ['repositories'] as const,
  repository: (repositoryId: string, viewSyncId = '') => ['repository', repositoryId, viewSyncId] as const,
  activeUserJobs: (account: string | null) => ['active-jobs', 'user', account] as const,
  userTrainingExperiment: (account: string | null, experimentId: string) => ['user', account, 'training', experimentId] as const,
  activeAdminJobs: ['active-jobs', 'admin'] as const,
  userSession: ['user', 'session'] as const,
}
