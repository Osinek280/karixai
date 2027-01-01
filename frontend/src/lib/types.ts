export type Status = {
  worker: boolean;
  failed: { id: number; kind: string; error: string; finished: string }[];
};
