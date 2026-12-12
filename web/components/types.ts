export type Asset = {
  id: string;
  name: string;
  sha: string;
  source: string;
  kind: string;
  ref?: boolean;
  count?: number;
  code?: string;
  ready?: boolean;
  smiles?: string;
  mw?: number;
  logp?: number;
  sequence?: Record<string, string>;
  method?: string;
  resolution?: number;
  residues?: number;
  atoms?: number;
  pdb?: string[];
  activities?: Record<string, unknown>[];
};
export type Pose = {
  validation?: Record<string, boolean | null>;
  score: number;
  sha: string;
  rmsd: number | null;
  contacts: Record<string, number>;
  clashes: number;
  bonds: number;
  overlaps: number;
  nearest: number;
};
export type Result = {
  poses: Pose[];
  engine: string;
  ligand: string;
  name: string;
  error?: string;
  seconds: number;
  unit: string;
  peakMiB: number;
  cpuSeconds: number;
};
export type Plan = {
  engines: string[];
  protein: string;
  ligands: string[];
  center: number[];
  size: number;
  modes: number;
  effort: number;
  seed: number;
  prep: string;
};
export type Campaign = {
  library: string;
  size: number;
  settings: {
    pilot: number;
    budget: number;
    compare: number;
    mode: string;
    maxMW: number;
    maxLogP: number;
  };
  stage: string;
  counts?: {
    eligible: number;
    tranches: number;
    invalid: number;
    duplicate: number;
    filtered: number;
  };
  rankings: {
    ligand: string;
    name: string;
    score: number;
    flags: number;
    sha: string;
  }[];
};
export type Job = {
  campaign?: Campaign;
  id: string;
  params: Plan;
  state: string;
  start: number;
  finish?: number;
  progress: number;
  results: Result[];
  logs: string[];
  comparisons: { ligand: string; a: string; b: string; rmsd: number }[];
};
export type Region = { center: number[]; contacts: Record<string, number> };
export type Chat = {
  text: string;
  answer: string;
  model: string;
  action: string;
  engines?: string[];
  contacts?: Record<string, number>;
  hits?: Region[];
  query?: string;
  db?: string;
};
export type Project = {
  id: string;
  name: string;
  assets: Asset[];
  jobs: Job[];
  history: Chat[];
  state: string;
  rev: number;
  sample: boolean;
};
export type Tools = Record<
  string,
  {
    name: string;
    version: string;
    license: string;
    operation: string;
    available: boolean;
    inputs: string;
    outputs: string;
    limitations: string;
    execution: string;
    hardware: string;
    benchmarks?: string;
    cost?: string;
  }
>;
export type Account = { id: string; username: string | null };
export type Summary = { id: string; name: string };
export const toggle = (xs: string[], key: string) =>
  xs.includes(key) ? xs.filter((x) => x !== key) : [...xs, key];
export const flags = (
  p: Pick<Pose, "clashes" | "bonds" | "overlaps" | "validation">,
) =>
  p.clashes +
  p.bonds +
  p.overlaps +
  Object.values(p.validation || {}).filter((v) => v === false).length;
export const active = (state?: string) =>
  state === "running" || state === "queued";
export async function api<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(
    "/api/" + path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "x-quantein": "1", "content-type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  const data = await response.json().catch(() => null);
  if (!response.ok || !data)
    throw Error(
      typeof data?.detail === "string"
        ? data.detail
        : data?.detail?.[0]?.msg || "Workspace unavailable. Retry in a moment.",
    );
  return data as T;
}
