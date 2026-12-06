export type SeverityLevel = "low" | "medium" | "high" | "critical";
export type HealthStatus = "healthy" | "warning" | "critical";

export interface SnapshotMeta {
  snapshot_id: string;
  source_path: string;
  created_at: string;
  row_count: number;
  byte_size: number;
  generation: number;
}

export interface ZipfPoint {
  rank: number;
  probability: number;
}

export interface TailLossResult {
  token_entropy_bits: number;
  type_token_ratio: number;
  rare_token_share: number;
  rare_token_survival_ratio: number;
  rare_token_count: number;
  category_entropy_bits: number | null;
  active_category_count: number | null;
  zipf_slope: number;
  vocab_size: number;
  total_tokens: number;
  zipf_curve: ZipfPoint[];
  duration_ms: number;
}

export interface DuplicateClusterSample {
  cluster_id: number;
  cluster_size: number;
  estimated_hamming: number;
  representative_text: string;
  near_duplicate_text: string;
}

export interface NearDupesResult {
  total_rows: number;
  analyzed_rows: number;
  sampled: boolean;
  exact_dup_rate: number;
  near_dup_rate: number;
  cluster_count: number;
  largest_cluster_size: number;
  top_clusters: DuplicateClusterSample[];
  duration_ms: number;
}

export interface CompressibilityResult {
  mean_compression_ratio: number;
  p90_compression_ratio: number;
  bytes_per_char: number;
  blocks_measured: number;
  duration_ms: number;
}

export interface SemanticSpreadResult {
  sample_size: number;
  mean_pairwise_cosine_dist: number;
  top5_pca_variance_ratio: number;
  effective_rank: number;
  embedding_dim: number;
  duration_ms: number;
}

export interface SnapshotSignals {
  snapshot_id: string;
  row_count: number;
  tail_loss: TailLossResult;
  near_dupes: NearDupesResult;
  compressibility: CompressibilityResult;
  semantic_spread: SemanticSpreadResult;
  total_duration_ms: number;
}

export interface RotSignals {
  lexical_diversity: number;
  duplicate_rate: number;
  compression_ratio: number;
  tail_entropy_drop: number;
  synthetic_probability: number;
}

export interface SnapshotReport {
  meta: SnapshotMeta;
  signals: RotSignals;
  rot_score: number;
  status: HealthStatus;
}

export interface CollapseAlert {
  alert_id: string;
  snapshot_id: string;
  severity: SeverityLevel;
  signal_name: string;
  observed_value: number;
  threshold: number;
  message: string;
}

export interface RadarReport {
  run_id: string;
  generated_at: string;
  snapshots: SnapshotReport[];
  alerts: CollapseAlert[];
  overall_status: HealthStatus;
  snapshot_signals: SnapshotSignals[];
}

export interface QuarantineResult {
  snapshot_id: string;
  input_rows: number;
  kept_rows: number;
  quarantined_rows: number;
  output_path: string;
  quarantine_path: string;
}

export interface QuarantineResponse extends QuarantineResult {
  download_url: string;
}

export interface HealthResponse {
  status: string;
  version: string;
  low_memory: boolean;
}

export interface ScanResponse {
  session_id: string;
  report: RadarReport;
}

export interface SimulateRequest {
  rows_per_snapshot: number;
  rot_schedule: number[];
  seed: number;
}

export interface QuarantineRequest {
  session_id: string;
  dedup_hamming?: number;
}
