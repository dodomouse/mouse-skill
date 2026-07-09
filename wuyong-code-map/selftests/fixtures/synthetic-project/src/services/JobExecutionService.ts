export class JobExecutionService {
  execute(jobId: string): string {
    return `execute:${jobId}`;
  }
}
