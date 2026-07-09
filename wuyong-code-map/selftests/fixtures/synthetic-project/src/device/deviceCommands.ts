export const START_JOB = "START_JOB";

export function buildDeviceCommand(jobId: string): string {
  return `${START_JOB}:${jobId}`;
}
