import type { CamposData, CamposGeo, CamposSimulation, CatalogItem, CopilotReply, CouncilReply, MemoryEpisode, MemoryPattern, MemoryRelevant, MemoryStats, SurveySample, TorchTrainResult, TrainResult, TrajectoryReply } from "./types";

export type LlmConfig = { provider: string; model: string; key: string };
let llmConfig: LlmConfig | undefined;
export const setLlmConfig = (config?: LlmConfig) => { llmConfig = config; };

async function post(path: string, body: unknown, useLlm = false) {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (useLlm && llmConfig) {
    headers["X-LLM-Provider"] = llmConfig.provider;
    headers["X-LLM-Model"] = llmConfig.model;
    if (llmConfig.key) headers["X-LLM-Key"] = llmConfig.key;
  }
  const r = await fetch(path, {
    method: "POST",
    headers,
    body: JSON.stringify(body),
  });
  const result = await r.json();
  if (useLlm && !r.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Copilot request failed.");
  return result;
}

export const api = {
  command: (command: string) => post("/api/command", { command }),
  setpoints: (sp: Record<string, unknown>) => post("/api/setpoints", sp),
  spec: (id_key: string) => post("/api/spec", { id_key }),
  releaseAi: () => post("/api/ai/release", {}),
  drillRisk: (scenario: string, intensity: number) => post("/api/ai/drill_risk", { scenario, intensity }),
  whatif: (body: Record<string, unknown>) => post("/api/ai/whatif", body),
  copilot: (question: string): Promise<CopilotReply> =>
    post("/api/copilot", { question }, true),
  council: (question?: string): Promise<CouncilReply> =>
    post("/api/council", { question: question ?? null }, true),
  trajectory: (inc: SurveySample[], azi: SurveySample[], horizon_m = 150): Promise<TrajectoryReply> =>
    post("/api/ai/trajectory", { inc, azi, horizon_m }),
  memoryEpisodes: async (limit = 20): Promise<{ episodes: MemoryEpisode[]; stats: MemoryStats }> => {
    const r = await fetch(`/api/memory/episodes?limit=${limit}`);
    return r.json();
  },
  memoryStats: async (): Promise<{ stats: MemoryStats; patterns: { patterns: MemoryPattern[]; total_success: number } }> => {
    const r = await fetch("/api/memory/stats");
    return r.json();
  },
  memoryRelevant: async (): Promise<MemoryRelevant> => {
    const r = await fetch("/api/memory/relevant?n=5");
    return r.json();
  },
  memoryTrain: (): Promise<TrainResult> => post("/api/memory/train", {}),
  memoryTrainTorch: (): Promise<TorchTrainResult> => post("/api/memory/train_torch", {}),
  memoryPressureTest: (body: {
    passed: boolean;
    target: number;
    decay: number;
    seal_margin: number;
    peak: number;
    duration: number;
    notes?: string;
  }) => post("/api/memory/pressure_test", body),
  memoryIntervention: (body: { action: string; value?: number; agent?: string; notes?: string }) =>
    post("/api/memory/intervention", body),
  camposData: async (): Promise<CamposData> => {
    const r = await fetch("/api/campos/data");
    return r.json();
  },
  camposLoad: (): Promise<{ ok: boolean; import: { imported: number; total: number }; model: TrainResult; data: CamposData }> =>
    post("/api/campos/load", {}),
  camposLoadCsv: (body: { formation_csv: string; episodes_csv?: string; drilling_csv?: string }): Promise<{ ok: boolean; import: { imported: number; total: number }; model: TrainResult; data: CamposData }> =>
    post("/api/campos/load_csv", body),
  camposSimulate: (): Promise<CamposSimulation> => post("/api/campos/simulate", {}),
  camposGeo: (): Promise<CamposGeo> => post("/api/campos/geo", {}),
  camposGeoCsv: (body: { formation_csv: string }): Promise<CamposGeo> => post("/api/campos/geo_csv", body),
  prospectivityVolume: async (seed = 73) => {
    const r = await fetch(`/api/prospectivity/volume?seed=${seed}`);
    if (!r.ok) throw new Error(`Prospectivity engine returned ${r.status}`);
    return r.json();
  },
  activateScientificStudy: (body: { name: string; csv_text: string; crs: string; xy_unit: string; depth_unit: string; depth_reference: string }) =>
    post("/api/studies/validate-and-activate", body),
  force2020Summary: async () => {
    const r = await fetch("/api/force2020/visualization");
    if (!r.ok) throw new Error(`FORCE API returned ${r.status}`);
    return r.json();
  },
  catalog: async (): Promise<CatalogItem[]> => {
    const r = await fetch("/api/catalog");
    return (await r.json()).catalog;
  },
  health: async (): Promise<{ status: string; copilot_mode: string }> => {
    const r = await fetch("/api/health");
    return r.json();
  },
};
