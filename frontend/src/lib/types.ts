export interface Alarm {
  level: "critical" | "warning" | "info";
  code: string;
  msg: string;
}

export interface Snapshot {
  t: number;
  phase: string;
  jslot_released: boolean;
  spec: {
    id_key: string;
    casing_size_in: number;
    packer_od_in: number;
    packer_id_in: number;
    max_working_pressure_psi: number;
    tensile_rating_lb: number;
    length_in: number;
  };
  surface: {
    rotation_rpm: number;
    accumulated_turns: number;
    set_down_weight_klbf: number;
    tubing_surface_psi: number;
    annulus_surface_psi: number;
  };
  downhole: {
    tvd_ft: number;
    tubing_pressure_psi: number;
    annulus_pressure_psi: number;
    differential_psi: number;
    hydrostatic_psi: number;
    tubing_temp_avg_f: number;
    bht_f: number;
  };
  packer: {
    phase: string;
    energized: boolean;
    element_contact_psi: number;
    seal_capacity_psi: number;
    seal_margin_psi: number;
    sealing: boolean;
    slip_capacity_lbf: number;
    hydraulic_holddown_lbf: number;
    upward_force_lbf: number;
    hold_margin_lbf: number;
    holding: boolean;
    pressure_utilization: number;
  };
  tubing: {
    dl_piston_in: number;
    dl_buckling_in: number;
    dl_ballooning_in: number;
    dl_temperature_in: number;
    dl_total_free_in: number;
    piston_force_lbf: number;
    fictitious_force_lbf: number;
    packer_axial_force_lbf: number;
    neutral_point_ft: number;
  };
  alarms: Alarm[];
  envelope: { max_working_pressure_psi: number; tensile_rating_lb: number };
  ai?: { active: boolean; thought: string; events: number; log?: { t: number; msg: string }[] };
  physics?: DepthProfiles;
}

export interface DepthProfiles {
  n: number;
  tvd_ft: number;
  depth_ft: number[];
  pressure_tubing_psi: number[];
  pressure_annulus_psi: number[];
  temp_fluid_f: number[];
  temp_geothermal_f: number[];
  axial_force_lbf: number[];
  neutral_point_ft: number;
}

export interface CatalogItem {
  id_key: string;
  casing_size_in: number;
  packer_od_in: number;
  packer_id_in: number;
  max_working_pressure_psi: number;
  tensile_rating_lb: number;
}

export interface RagSource {
  id: string;
  source: string;
  score: number;
}

export interface CopilotReply {
  answer: string;
  mode: string;
  tools_used: string[];
  rag_sources?: RagSource[];
  rag_backend?: string | null;
  safety_banner: string | null;
  note?: string | null;
}

export type Vote = "GO" | "CAUTION" | "HOLD";

export interface CouncilOpinion {
  id: string;
  name: string;
  icon: string;
  vote: Vote;
  headline: string;
  rationale: string;
  source: "llm" | "offline";
}

export interface CouncilReply {
  mode: string;
  question: string | null;
  brief: string;
  opinions: CouncilOpinion[];
  consensus: {
    verdict: Vote;
    tally: Record<Vote, number>;
    dissent: string[];
    summary: string;
  };
}

export interface TrajChannel {
  name: string;
  kind: "inc" | "azi";
  error?: string;
  value_now: number;
  md_now: number;
  short: { rate_per30: number; r2: number };
  long: { rate_per30: number; r2: number };
  aligned: boolean;
  delta_rate: number;
  direction: string;
  confidence: number;
  compass: { signal: string; badges: string[]; signs: Record<string, number> };
  projection: { md: number; value: number; lo: number; hi: number }[];
  projected_at_horizon: { md: number; value: number; lo: number; hi: number };
  plan?: { status: "on-plan" | "converging" | "diverging"; gap_now: number; gap_projected: number; plan_at_horizon: number };
}

export interface TrajectoryReply {
  horizon_m: number;
  channels: TrajChannel[];
  overall_confidence: number;
  plan_verdict: "on-plan" | "diverging" | "unknown";
  explanation: string;
}

export interface SurveySample { md: number; actual: number; plan?: number }

export interface MemoryEpisode {
  id: string; t: number; type: string; phase: string; spec_id: string;
  differential_psi: number; util_pct: number; axial_lbf: number; temp_f: number;
  action: string; reason: string; agent: string;
  outcome: "SUCCESS" | "PARTIAL" | "FAILURE" | "PENDING"; score: number; notes: string;
  tags: string[];
}

export interface MemoryStats {
  total: number; success_rate: number;
  types: Record<string, number>; outcomes: Record<string, number>; avg_score: number;
}

export interface MemoryPattern {
  name: string; count: number; avg_differential_psi: number;
  avg_util_pct: number; avg_axial_lbf: number; avg_duration_s: number;
}

export interface TrainResult {
  backend: "logistic" | "statistics" | "untrained";
  n_labelled: number; n_live?: number; n_seed?: number;
  train_accuracy?: number; log_loss?: number;
  weights?: Record<string, number>; reason?: string;
}

export interface TorchScatterPoint {
  differential_psi: number; util_pct: number; axial_lbf: number; temp_f: number;
  outcome: "SUCCESS" | "FAILURE"; p_success: number;
}

export interface TorchCharts {
  history: { epoch: number; loss: number; acc: number }[];
  importance: Record<string, number>;
  weights: Record<string, number>;
  roc: { fpr: number[]; tpr: number[]; auc: number };
  confusion: { tp: number; fp: number; tn: number; fn: number };
  distributions: Record<string, { success: number[]; failure: number[] }>;
  scatter: TorchScatterPoint[];
  features: string[];
}

export interface TorchTrainResult {
  backend: "pytorch" | "numpy" | "statistics";
  torch_version: string | null;
  torch_available: boolean;
  n_labelled: number; n_live: number; n_seed: number;
  train_accuracy?: number; log_loss?: number; auc?: number; epochs?: number;
  reason?: string;
  charts: TorchCharts | null;
}

export interface MemoryRelevant {
  has_experience: boolean;
  episodes: Pick<MemoryEpisode, "id" | "type" | "outcome" | "score" | "action" | "reason" | "agent" | "differential_psi" | "util_pct" | "phase" | "notes" | "t">[];
  n_success?: number;
  n_failure?: number;
  success_probability: number | null;
  recommendation: string;
}

export interface CamposFormation {
  formation_type: string;
  formation_name: string;
  depth_start: number;
  depth_end: number;
  thickness: number;
  porosity: number;
  permeability: number;
  pressure_gradient: number;
  temperature_gradient: number;
  water_saturation: number;
  oil_saturation: number;
  gas_saturation: number;
  reservoir_quality: number;
}

export interface CamposSample {
  depth: number;
  formation: string;
  pressure: number;
  temperature: number;
  rop: number;
  risk: number;
  oil_index: number;
}

export interface CamposSimulation {
  formations: CamposFormation[];
  samples: CamposSample[];
  summary: {
    target_depth: number;
    estimated_time_hr: number;
    max_risk: number;
    oil_index: number;
    best_zone: string;
    best_zone_depth: number[];
    source?: string;
  };
}

export interface CamposData {
  dataset: string;
  formations: CamposFormation[];
  episode_rows: number;
  drilling_rows: number;
  simulation: CamposSimulation;
}

export interface CamposGeo {
  surface: { x: number[]; y: number[]; z: number[][] };
  horizons: { name: string; top: number; base: number; quality: number; oil_saturation: number }[];
  structural_high: { x: number; y: number; relief_m: number };
  target: {
    x: number; y: number; relief_m: number;
    zone: string; depth_ft: [number, number]; reservoir_quality: number;
  } | null;
  recommendation: string;
}
