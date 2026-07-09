export const EXECUTE_JOB_ENDPOINT = "POST /api/jobs/:id/execute";

export function registerJobRoutes(router: { post: (path: string, handler: unknown) => void }, handler: unknown) {
  router.post("/api/jobs/:id/execute", handler);
}
