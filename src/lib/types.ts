export type Row = Record<string, string | number | boolean | null>;

export type Overview = {
  model: { name: string; version: string; datasets: number; metrics: number; triples: number };
  q3: { label: string; start: string; end: string; raw_sum: number; governed: number; overstatement: number };
  trend: { order_date_quarter: string; net_revenue: number }[];
  traps: { id: string; label: string; detail: string }[];
  proof: {
    snowflake_osi: { matching: number; total: number; round_trip_differences: number };
    dbt: { matching: number; total: number; dbt_version: string; metricflow_version: string; checked: string };
  };
  llm: { configured: boolean; model: string };
};

export type ModelField = {
  name: string; qualified: string; datatype: string | null; is_time: boolean; hidden: boolean;
  expression: string; description: string; synonyms: string[];
};
export type ModelMetric = {
  name: string; label: string; description: string; expression: string; synonyms: string[];
  direction: string | null; datatype: string | null; datasets: string[]; refs: string[]; excludes: string[];
};
export type ModelView = {
  name: string; version: string; description: string; instructions: string; yaml: string;
  validation: { errors: number; issues: { level: string; path: string; message: string }[] };
  datasets: { name: string; source: string; description: string; primary_key: string[]; synonyms: string[]; fields: ModelField[] }[];
  relationships: { name: string; from: string; to: string; cardinality: string; on: string[] }[];
  metrics: ModelMetric[];
  spans?: Record<string, [number, number]>;
};

export type GraphNode = {
  id: string; kind: "concept" | "metric" | "subclass"; label: string; description?: string;
  synonyms?: string[]; fields?: string[]; rule?: string; parent?: string; expression?: string;
  dataset?: string; metric?: string;
};
export type GraphEdge = {
  id: string; source: string; target: string; kind: "relationship" | "subClassOf" | "dependsOn" | "excludes";
  label: string; cardinality?: string;
};
export type OntologyView = {
  nodes: GraphNode[]; edges: GraphEdge[]; triples: number;
  sample_queries: { label: string; query: string }[];
};

export type QueryResult = { sql: string; params: string[]; columns: string[]; rows: Row[] };

export type Catalog = {
  metrics: { name: string; label: string; description: string }[];
  dimensions: { name: string; label: string; datatype: string | null; is_time: boolean; description: string }[];
  grains: string[];
};

export type AgentStep = { tool: string; arguments: Record<string, unknown>; sql: string | null; result: Record<string, unknown> };
export type AgentEvent =
  | { type: "thinking" }
  | { type: "step"; step: AgentStep }
  | { type: "done"; answer: string; error: string | null; rows: Row[] }
  | { type: "error"; message: string };

export type NaiveResult = {
  answer: string; sql: string | null; error: string | null; rows: Row[];
  traps: { id: string; label: string; handled: boolean }[];
};

export type Highlight = { file: string; start: number; end: number };
export type Concept = {
  id: string; ref: string; kind: string; label: string; change: string;
  highlights: { snowflake: Highlight[]; osi: Highlight[]; dbt: Highlight[] };
};
export type PaneFile = { path: string; language: "yaml" | "sql"; text: string };
export type Evidence = {
  generated_at: string; versions: { dbt: string; metricflow: string }; all_match: boolean;
  dbt_build: string; mf_validate_configs: string;
  checks: { check: string; group_by: string[]; start: string | null; end: string | null;
    comparisons: { breakdown: string; metric: string; osi: number; metricflow: number; match: boolean }[] }[];
};
export type ConversionView = {
  panes: Record<"snowflake" | "osi" | "dbt", { title: string; files: PaneFile[] }>;
  concepts: Concept[];
  notes: { snowflake_to_osi: string[]; osi_to_dbt: string[] };
  metrics: Record<string, { dbt_metric: string; type: string; inputs?: string[]; agg?: string }>;
  evidence: Evidence;
};

export type InterchangeView = {
  snowflake_yaml: string; osi_yaml: string; import_notes: string[]; round_trip_diff: string[];
  round_trip_yaml: string; export_yaml: string; export_notes: string[]; converted_valid: boolean;
  tables: number; datasets: number;
};
