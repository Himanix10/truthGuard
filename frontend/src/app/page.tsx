"use client";

import { useState, useEffect, useCallback, useRef } from "react";

const BACKEND_URL =
  process.env.NEXT_PUBLIC_API_URL ||
  (typeof window !== "undefined" && window.location.hostname === "127.0.0.1"
    ? "http://127.0.0.1:8000"
    : "http://localhost:8000");

// ─── Types ────────────────────────────────────────────────────────────────────

interface UploadedDoc {
  filename: string;
  saved_filename: string;
  file_size_bytes: number;
}

interface Citation {
  citation_id: number;
  filename: string;
  saved_filename?: string;
  document_title?: string;
  document_identifier?: string;
  effective_or_issue_date?: string;
  quoted_snippet?: string;
}

interface ConflictItem {
  issue_type?: string;
  issue?: string;
  description?: string;
  evidence?: string;
  severity?: string;
}

interface StorageStatus {
  backend: "local" | "aws" | string;
  adapters: {
    DocumentStore: string;
    GraphSnapshotStore: string;
    MetadataAuditStore: string;
  };
  targets: {
    store_dir?: string;
    sqlite_db?: string;
    bucket?: string | null;
    metadata_table?: string | null;
    audit_table?: string | null;
    snapshot_target?: string | null;
  };
  last_snapshot_id?: string | null;
  last_snapshot_at?: string | null;
  snapshot_source?: string | null;
  snapshots_count?: number;
}

interface AskResult {
  outcome: "RESOLVED" | "CONFLICT" | "ABSTAIN";
  final_answer: string;
  explanation: string;
  citations: Citation[];
  conflicting_evidence: ConflictItem[];
  abstention_reason?: string;
  resolution_basis?: string;
  critic_status: string;
  critic_issues_count: number;
}

interface GraphNode {
  id: string;
  filename?: string;
  original_filename?: string;
  saved_filename?: string;
  title?: string;
  document_title?: string;
  effective_date?: string;
  issue_date?: string;
  publication_or_issue_date?: string;
  version?: string;
  version_number?: string;
  document_identifier?: string;
  policy_or_document_identifier?: string;
  scope?: string;
  geographic_or_organizational_scope?: string;
  amendment_status?: boolean;
  appears_amendment_or_replacement?: boolean;
  parent_policy_identifier?: string;
  referenced_parent_or_previous_policy_identifier?: string;
}

interface GraphEdge {
  source: string;
  target: string;
  relationship: "SUPERSEDES" | "AMENDS" | "SAME_POLICY" | "RELATED_TO" | string;
  type?: string;
  source_identifier?: string;
  target_identifier?: string;
  evidence?: string;
}

// ─── Compare Types ────────────────────────────────────────────────────────────

interface DocMetadata {
  document_title?: string;
  version?: string;
  issue_date?: string;
  effective_date?: string;
  scope?: string;
  policy_or_document_identifier?: string;
}

interface DocumentCompareSide {
  filename: string;
  saved_filename?: string;
  is_empty: boolean;
  metadata: DocMetadata;
  passages: string[];
}

interface ComparisonDifference {
  category: string;
  doc_a_value: string;
  doc_b_value: string;
  description: string;
  is_conflicting: boolean;
}

interface CompareCitation {
  citation_id: number;
  filename: string;
  saved_filename?: string;
  title?: string;
  date?: string;
  snippet: string;
}

interface CompareResult {
  status: string;
  outcome: "RESOLVED" | "CONFLICT" | "ABSTAIN";
  relationship?: "SUPERSEDES" | "AMENDS" | "SAME_POLICY" | "RELATED_TO" | string | null;
  relationship_direction?: string | null;
  relationship_evidence?: string | null;
  document_a: DocumentCompareSide;
  document_b: DocumentCompareSide;
  differences: ComparisonDifference[];
  differences_count: number;
  conflict?: {
    conflict_type?: string;
    short_explanation?: string;
    explanation?: string;
    appears_resolvable?: boolean;
    resolvability_reason?: string;
    evidence_snippets?: Array<{ filename: string; snippet: string }>;
  } | null;
  explanation: string;
  citations: CompareCitation[];
}

const RELATIONSHIP_CONFIG: Record<
  string,
  {
    color: string;
    label: string;
    badgeBg: string;
    badgeText: string;
    border: string;
    dash: string;
    strokeWidth: number;
    description: string;
  }
> = {
  SUPERSEDES: {
    color: "#ef4444",
    label: "SUPERSEDES",
    badgeBg: "bg-rose-50",
    badgeText: "text-rose-700",
    border: "border-rose-300",
    dash: "none",
    strokeWidth: 2.5,
    description: "Explicitly replaces or overrides a prior policy",
  },
  AMENDS: {
    color: "#f59e0b",
    label: "AMENDS",
    badgeBg: "bg-amber-50",
    badgeText: "text-amber-700",
    border: "border-amber-300",
    dash: "6 4",
    strokeWidth: 2.5,
    description: "Modifies or updates specific rules of a parent policy",
  },
  SAME_POLICY: {
    color: "#10b981",
    label: "SAME_POLICY",
    badgeBg: "bg-emerald-50",
    badgeText: "text-emerald-700",
    border: "border-emerald-300",
    dash: "3 3",
    strokeWidth: 2.5,
    description: "Shares the same policy identifier across versions",
  },
  RELATED_TO: {
    color: "#6366f1",
    label: "RELATED_TO",
    badgeBg: "bg-indigo-50",
    badgeText: "text-indigo-700",
    border: "border-indigo-300",
    dash: "8 4",
    strokeWidth: 2,
    description: "Cross-references or contextual provenance relationship",
  },
};

function computeGraphLayout(nodes: GraphNode[], edges: GraphEdge[], width = 860, height = 480) {
  const pos: Record<string, { x: number; y: number }> = {};
  const N = nodes.length;
  if (N === 0) return pos;

  const cx = width / 2;
  const cy = height / 2;
  const radius = Math.min(width * 0.36, height * 0.36, 150 + N * 8);

  nodes.forEach((n, i) => {
    const angle = (2 * Math.PI * i) / N - Math.PI / 2;
    pos[n.id] = {
      x: cx + radius * Math.cos(angle),
      y: cy + radius * Math.sin(angle),
    };
  });

  for (let iter = 0; iter < 50; iter++) {
    for (let i = 0; i < N; i++) {
      for (let j = i + 1; j < N; j++) {
        const id1 = nodes[i].id;
        const id2 = nodes[j].id;
        const p1 = pos[id1];
        const p2 = pos[id2];
        if (!p1 || !p2) continue;
        const dx = p2.x - p1.x;
        const dy = p2.y - p1.y;
        const dist = Math.sqrt(dx * dx + dy * dy) || 1;
        if (dist < 160) {
          const force = ((160 - dist) / dist) * 0.14;
          p1.x -= dx * force;
          p1.y -= dy * force;
          p2.x += dx * force;
          p2.y += dy * force;
        }
      }
    }

    edges.forEach((e) => {
      const p1 = pos[e.source];
      const p2 = pos[e.target];
      if (p1 && p2) {
        const dx = p2.x - p1.x;
        const dy = p2.y - p1.y;
        const dist = Math.sqrt(dx * dx + dy * dy) || 1;
        const targetDist = 130;
        const force = (dist - targetDist) * 0.05;
        p1.x += (dx / dist) * force;
        p1.y += (dy / dist) * force;
        p2.x -= (dx / dist) * force;
        p2.y -= (dy / dist) * force;
      }
    });

    nodes.forEach((n) => {
      const p = pos[n.id];
      if (p) {
        p.x = Math.max(65, Math.min(width - 65, p.x));
        p.y = Math.max(45, Math.min(height - 45, p.y));
      }
    });
  }

  return pos;
}

function formatReadableProvenance(text: string): string {
  if (!text) return "";
  return text
    .replace(/\b[0-9a-f]{8}_(?=[A-Za-z0-9])/gi, "")
    .replace(/_{2,}/g, " ")
    .replace(/\.pdf'/g, ".pdf'")
    .trim();
}

function renderInlineAnswer(text: string) {
  const parts = text.split(/(\[\d+\])/g);
  return parts.map((part, idx) => {
    const m = part.match(/^\[(\d+)\]$/);
    if (m) {
      return (
        <sup
          key={idx}
          className="inline-flex items-center justify-center ml-0.5 mr-0.5 px-1.5 py-0.5 rounded-md bg-emerald-100 text-[#0d4a3e] font-bold text-[10px] leading-none border border-emerald-200/80 align-baseline"
        >
          {m[1]}
        </sup>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

// ─── Small UI Components ──────────────────────────────────────────────────────

function Spinner({ size = "h-4 w-4" }: { size?: string }) {
  return (
    <svg className={`animate-spin ${size} text-current`} xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
    </svg>
  );
}

function OutcomeBadge({ outcome }: { outcome: string }) {
  const cfg: Record<string, { bg: string; text: string; border: string; icon: string; label: string }> = {
    RESOLVED: {
      bg: "bg-emerald-50",
      text: "text-emerald-800",
      border: "border-emerald-300",
      icon: "✓",
      label: "RESOLVED",
    },
    CONFLICT: {
      bg: "bg-amber-50",
      text: "text-amber-800",
      border: "border-amber-300",
      icon: "⚡",
      label: "CONFLICT",
    },
    ABSTAIN: {
      bg: "bg-slate-100",
      text: "text-slate-700",
      border: "border-slate-300",
      icon: "–",
      label: "ABSTAIN",
    },
  };
  const c = cfg[outcome] ?? cfg.ABSTAIN;
  return (
    <span className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold border ${c.bg} ${c.text} ${c.border}`}>
      <span>{c.icon}</span>
      {c.label}
    </span>
  );
}

function RelationshipBadge({
  relationship,
  direction,
  evidence,
}: {
  relationship?: string | null;
  direction?: string | null;
  evidence?: string | null;
}) {
  if (!relationship) {
    return (
      <div className="inline-flex items-center gap-2 text-xs text-slate-500 bg-slate-50 border border-slate-200 px-3 py-1.5 rounded-lg shadow-2xs">
        <span className="w-2 h-2 rounded-full bg-slate-400" />
        <span className="font-semibold text-slate-700">No Explicit TPCG Link</span>
        <span className="text-[11px] text-slate-400 hidden sm:inline">(Independent / concurrent policies)</span>
      </div>
    );
  }

  const relUpper = relationship.toUpperCase();
  const cfg = RELATIONSHIP_CONFIG[relUpper] || {
    color: "#6366f1",
    label: relUpper,
    badgeBg: "bg-indigo-50",
    badgeText: "text-indigo-700",
    border: "border-indigo-300",
    description: "Relationship",
  };

  return (
    <div className={`inline-flex flex-col sm:flex-row sm:items-center gap-2 px-3.5 py-1.5 rounded-xl border ${cfg.badgeBg} ${cfg.border} shadow-2xs`}>
      <div className="flex items-center gap-2">
        <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: cfg.color }} />
        <span className={`text-xs font-bold tracking-wide ${cfg.badgeText}`}>{cfg.label}</span>
        {direction && (
          <span className="text-[11px] font-semibold text-slate-700 bg-white/90 px-2 py-0.5 rounded border border-slate-200">
            {direction}
          </span>
        )}
      </div>
      {evidence && (
        <span className="text-[11px] text-slate-600 italic sm:border-l sm:border-slate-300 sm:pl-2">
          {evidence}
        </span>
      )}
    </div>
  );
}

// ─── Main Page ────────────────────────────────────────────────────────────────

export default function Home() {
  // ── Navigation Tab ──
  const [activeTab, setActiveTab] = useState<"ask" | "compare">("ask");

  // ── Connection & Storage Status ──
  const [connectionStatus, setConnectionStatus] = useState<"checking" | "connected" | "disconnected">("checking");
  const [storageStatus, setStorageStatus] = useState<StorageStatus | null>(null);
  const [showStorageDetails, setShowStorageDetails] = useState(false);
  const [isLoadingConnection, setIsLoadingConnection] = useState(true);

  // ── Upload ──
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [uploadFeedback, setUploadFeedback] = useState<{ type: "success" | "error"; message: string } | null>(null);
  const [uploadedDocs, setUploadedDocs] = useState<UploadedDoc[]>([]);
  const [docSearch, setDocSearch] = useState("");
  const [isLoadingDocs, setIsLoadingDocs] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // ── Compare ──
  const [compareDocA, setCompareDocA] = useState<string>("");
  const [compareDocB, setCompareDocB] = useState<string>("");
  const [isComparing, setIsComparing] = useState(false);
  const [compareResult, setCompareResult] = useState<CompareResult | null>(null);
  const [compareError, setCompareError] = useState<string | null>(null);

  // ── Graph ──
  const [graphNodes, setGraphNodes] = useState<GraphNode[]>([]);
  const [graphEdges, setGraphEdges] = useState<GraphEdge[]>([]);
  const [nodePositions, setNodePositions] = useState<Record<string, { x: number; y: number }>>({});
  const [selectedGraphNodeId, setSelectedGraphNodeId] = useState<string | null>(null);
  const [isRebuildingGraph, setIsRebuildingGraph] = useState(false);
  const [graphFilter, setGraphFilter] = useState<string>("ALL");
  const [showConnectedOnly, setShowConnectedOnly] = useState<boolean>(true);
  const [graphZoom, setGraphZoom] = useState<number>(1);
  const [draggingNodeId, setDraggingNodeId] = useState<string | null>(null);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const dragRafRef = useRef<number | null>(null);
  const pendingDragRef = useRef<{ id: string; x: number; y: number } | null>(null);

  // ── Ask ──
  const [question, setQuestion] = useState("");
  const [isAsking, setIsAsking] = useState(false);
  const [askResult, setAskResult] = useState<AskResult | null>(null);
  const [askLatencyMs, setAskLatencyMs] = useState<number | null>(null);
  const [showProvenanceDetails, setShowProvenanceDetails] = useState<boolean>(false);
  const [expandedCitations, setExpandedCitations] = useState<Record<number, boolean>>({});
  const [askError, setAskError] = useState<string | null>(null);

  // ── Demo Questions ──
  const DEMO_CASES = [
    {
      id: "vpn-direct",
      label: "Direct rule (No conflict)",
      dotColor: "bg-emerald-500",
      question: "What is the current maximum VPN or ZTNA session timeout and tunneling requirement for remote employees?",
    },
    {
      id: "orig-resolved-conflict",
      label: "Conflict resolved (Chronos)",
      dotColor: "bg-amber-500",
      question: "Under Global Information Security Policy (POL-SEC-2025-009 vs POL-SEC-2022-001), which policy version applies to corporate assets?",
    },
    {
      id: "vanguard-pl-carryover",
      label: "Kolkata PTO carry-over",
      dotColor: "bg-teal-600",
      question: "I work at the Kolkata office and have 18 unused PTO/Privilege Leave days at the end of December 2026. How many days can I carry over to 2027?",
    },
    {
      id: "board-resolution-55km",
      label: "Board Resolution: 55 km RTO",
      dotColor: "bg-indigo-500",
      question: "I live 55 km from the Kolkata office and I am a Senior Software Engineer (Band 3). How many days per week do I need to come into the office right now?",
    },
    {
      id: "unsupported-abstain",
      label: "Missing topic (Abstain)",
      dotColor: "bg-slate-400",
      question: "What post-quantum lattice key escrow parameters are mandated for satellite orbital telemetry downlinks?",
    },
  ];

  // ── Check Connection ──
  const checkConnection = useCallback(async () => {
    setIsLoadingConnection(true);
    setConnectionStatus("checking");
    const candidates = [
      BACKEND_URL,
      "http://localhost:8000",
      "http://127.0.0.1:8000",
    ];
    let connected = false;
    for (const base of candidates) {
      try {
        const resp = await fetch(`${base}/health`, { cache: "no-store" });
        const data = await resp.json().catch(() => null);
        if (resp.ok && data?.status === "healthy") {
          connected = true;
          if (data?.storage) {
            setStorageStatus(data.storage as StorageStatus);
          }
          break;
        }
      } catch {
        // try next candidate
      }
    }
    setConnectionStatus(connected ? "connected" : "disconnected");
    setIsLoadingConnection(false);
  }, []);

  useEffect(() => {
    checkConnection();
  }, [checkConnection]);

  // ── Fetch Graph Data ──
  const fetchGraphData = useCallback(async () => {
    setIsLoadingDocs(true);
    try {
      const resp = await fetch(`${BACKEND_URL}/graph`, { cache: "no-store" });
      if (!resp.ok) return;
      const data = await resp.json();
      const rawNodes: GraphNode[] = data.nodes ?? [];
      const rawEdges: GraphEdge[] = data.edges ?? [];
      setGraphNodes(rawNodes);
      setGraphEdges(rawEdges);
      const docs = rawNodes.map((n) => ({
        filename: n.original_filename || n.filename || n.id || "Unknown",
        saved_filename: n.saved_filename || n.id || "",
        file_size_bytes: 0,
      }));
      setUploadedDocs(docs);
      if (docs.length >= 1) {
        setCompareDocA((prev) => prev || docs[0].saved_filename || docs[0].filename);
      }
      if (docs.length >= 2) {
        setCompareDocB((prev) => prev || docs[1].saved_filename || docs[1].filename);
      }
      setNodePositions((prev) => {
        const allKnown = rawNodes.length > 0 && rawNodes.every((n) => prev[n.id]);
        if (allKnown && rawNodes.length === Object.keys(prev).length) {
          return prev;
        }
        return computeGraphLayout(rawNodes, rawEdges);
      });
    } catch {
      // ignore
    } finally {
      setIsLoadingDocs(false);
    }
  }, []);

  useEffect(() => {
    fetchGraphData();
  }, [fetchGraphData]);

  // ── Rebuild Graph ──
  const handleRebuildAndRefreshGraph = async () => {
    setIsRebuildingGraph(true);
    try {
      const rebuildResp = await fetch(`${BACKEND_URL}/graph/rebuild`, { method: "POST" });
      if (rebuildResp.ok) {
        const data = await rebuildResp.json();
        const rawNodes: GraphNode[] = data.nodes ?? [];
        const rawEdges: GraphEdge[] = data.edges ?? [];
        setGraphNodes(rawNodes);
        setGraphEdges(rawEdges);
        const docs = rawNodes.map((n) => ({
          filename: n.original_filename || n.filename || n.id || "Unknown",
          saved_filename: n.saved_filename || n.id || "",
          file_size_bytes: 0,
        }));
        setUploadedDocs(docs);
        if (docs.length >= 1) {
          setCompareDocA((prev) => prev || docs[0].saved_filename || docs[0].filename);
        }
        if (docs.length >= 2) {
          setCompareDocB((prev) => prev || docs[1].saved_filename || docs[1].filename);
        }
        const newPos = computeGraphLayout(rawNodes, rawEdges);
        setNodePositions(newPos);
        await checkConnection();
      } else {
        await fetchGraphData();
      }
    } catch {
      await fetchGraphData();
    } finally {
      setIsRebuildingGraph(false);
    }
  };

  // ── Drag Handlers ──
  const handleNodeMouseDown = (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setDraggingNodeId(id);
    setSelectedGraphNodeId(id);
  };

  const handleSvgMouseMove = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!draggingNodeId || !svgRef.current) return;
    const rect = svgRef.current.getBoundingClientRect();
    const vbW = 860 / graphZoom;
    const vbH = 480 / graphZoom;
    const vbX = (860 - vbW) / 2;
    const vbY = (480 - vbH) / 2;
    const x = Math.max(45, Math.min(815, vbX + ((e.clientX - rect.left) / rect.width) * vbW));
    const y = Math.max(40, Math.min(440, vbY + ((e.clientY - rect.top) / rect.height) * vbH));
    pendingDragRef.current = { id: draggingNodeId, x, y };
    if (dragRafRef.current === null) {
      dragRafRef.current = window.requestAnimationFrame(() => {
        dragRafRef.current = null;
        const next = pendingDragRef.current;
        if (!next) return;
        setNodePositions((prev) => ({
          ...prev,
          [next.id]: { x: next.x, y: next.y },
        }));
      });
    }
  };

  const handleSvgMouseUp = () => {
    if (dragRafRef.current !== null) {
      window.cancelAnimationFrame(dragRafRef.current);
      dragRafRef.current = null;
    }
    pendingDragRef.current = null;
    setDraggingNodeId(null);
  };

  // ── Upload ──
  const validateAndSetFile = (file: File) => {
    setUploadFeedback(null);
    const ext = file.name.split(".").pop()?.toLowerCase();
    if (ext !== "pdf" && ext !== "txt") {
      setUploadFeedback({ type: "error", message: "Only PDF (.pdf) and Text (.txt) files are supported." });
      return;
    }
    setSelectedFile(file);
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files?.[0]) validateAndSetFile(e.target.files[0]);
  };

  const handleRemoveFile = () => {
    setSelectedFile(null);
    setUploadFeedback(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const handleUpload = async () => {
    if (!selectedFile) return;
    setIsUploading(true);
    setUploadFeedback(null);
    const formData = new FormData();
    formData.append("file", selectedFile);
    try {
      const resp = await fetch(`${BACKEND_URL}/upload`, { method: "POST", body: formData });
      const data = await resp.json().catch(() => null);
      if (resp.ok && data?.status === "success") {
        setUploadFeedback({
          type: "success",
          message: `"${data.original_filename}" uploaded successfully.`,
        });
        handleRemoveFile();
        await handleRebuildAndRefreshGraph();
      } else {
        setUploadFeedback({ type: "error", message: data?.detail ?? "Upload failed." });
      }
    } catch {
      setUploadFeedback({ type: "error", message: "Could not reach backend at http://localhost:8000." });
    } finally {
      setIsUploading(false);
    }
  };

  // ── Ask ──
  const handleAsk = async (queryToAsk?: string) => {
    const q = (queryToAsk ?? question).trim();
    if (!q) return;
    setIsAsking(true);
    setAskResult(null);
    setAskLatencyMs(null);
    setExpandedCitations({});
    setAskError(null);
    const t0 = performance.now();
    try {
      const resp = await fetch(`${BACKEND_URL}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, top_k: 5 }),
      });
      const data = await resp.json().catch(() => null);
      if (resp.ok && data?.status === "success") {
        const res = data as AskResult;
        setAskLatencyMs(Math.round(performance.now() - t0));
        setShowProvenanceDetails(res.outcome !== "RESOLVED" || (res.conflicting_evidence?.length ?? 0) > 0);
        setAskResult(res);
      } else {
        setAskError(data?.detail ?? "The backend returned an unexpected error.");
      }
    } catch {
      setAskError("Could not reach backend at http://localhost:8000.");
    } finally {
      setIsAsking(false);
    }
  };

  // ── Compare Actions ──
  const handleCompare = async (overrideA?: string, overrideB?: string) => {
    const fileA = (overrideA !== undefined ? overrideA : compareDocA).trim();
    const fileB = (overrideB !== undefined ? overrideB : compareDocB).trim();

    if (!fileA || !fileB) {
      setCompareError("Please select both Document A and Document B from the dropdowns.");
      return;
    }

    setIsComparing(true);
    setCompareResult(null);
    setCompareError(null);

    try {
      const resp = await fetch(`${BACKEND_URL}/compare`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ file_a: fileA, file_b: fileB }),
      });
      const data = await resp.json().catch(() => null);
      if (resp.ok && data?.status === "success") {
        setCompareResult(data as CompareResult);
      } else {
        setCompareError(data?.detail ?? "Comparison failed. Please verify that both documents exist.");
      }
    } catch {
      setCompareError("Could not reach backend at " + BACKEND_URL);
    } finally {
      setIsComparing(false);
    }
  };

  const handleSwapCompareDocs = () => {
    const temp = compareDocA;
    setCompareDocA(compareDocB);
    setCompareDocB(temp);
    if (compareResult) {
      handleCompare(compareDocB, temp);
    }
  };

  const handleSampleCompare = (caseType: "supersession" | "scope" | "empty") => {
    const findDoc = (keywords: string[]) => {
      const match = uploadedDocs.find((d) =>
        keywords.some(
          (kw) =>
            d.filename.toLowerCase().includes(kw.toLowerCase()) ||
            d.saved_filename.toLowerCase().includes(kw.toLowerCase())
        )
      );
      return match ? match.saved_filename || match.filename : "";
    };

    let targetA = "";
    let targetB = "";

    if (caseType === "supersession") {
      targetA = findDoc(["2025", "0ffd9648", "sec_policy.txt"]) || "sec_policy.txt";
      targetB = findDoc(["2022", "3222c150", "sec_policy_2022.txt"]) || "sec_policy_2022.txt";
    } else if (caseType === "scope") {
      targetA = findDoc(["8c126522", "global_governance"]) || "global_governance.txt";
      targetB = findDoc(["6605bf30", "apac_governance"]) || "apac_governance.pdf";
    } else if (caseType === "empty") {
      targetA = findDoc(["6c4ab9ba", "blank", "empty"]) || "blank.pdf";
      targetB = findDoc(["3222c150", "sec_policy_2022"]) || "sec_policy_2022.txt";
    }

    if (targetA && targetB) {
      setCompareDocA(targetA);
      setCompareDocB(targetB);
      handleCompare(targetA, targetB);
    }
  };

  return (
    <div className="min-h-screen bg-[radial-gradient(ellipse_at_top_left,_var(--tw-gradient-stops))] from-teal-50/75 via-slate-50 to-orange-50/40 py-6 sm:py-10 px-3 sm:px-8 flex justify-center items-start font-sans text-slate-800 antialiased">
      <main className="w-full max-w-6xl bg-white rounded-[28px] shadow-[0_20px_50px_-16px_rgba(13,74,62,0.08),0_4px_16px_-4px_rgba(15,23,42,0.04)] border border-slate-200/80 p-5 sm:p-9 space-y-6">
        
        {/* ── Top Header ── */}
        <header className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-slate-100">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-[#0d4a3e] to-[#136353] flex items-center justify-center text-white shadow-sm ring-1 ring-[#0d4a3e]/20">
              <svg className="w-4.5 h-4.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.2} d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z" />
              </svg>
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold text-slate-900 text-base tracking-tight">TruthGuard</span>
                <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-emerald-50 text-[#0d4a3e] border border-emerald-200/80">
                  Chronos
                </span>
              </div>
              <p className="text-[11px] text-slate-400 hidden sm:block">
                Temporal Provenance Conflict Graph &amp; Policy Arbitrator
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            {storageStatus && (
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setShowStorageDetails((v) => !v)}
                  title="Read-only Storage Backend Status — click to inspect adapters"
                  className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium border transition-colors ${
                    storageStatus.backend === "aws"
                      ? "bg-amber-50/90 border-amber-200 text-amber-900 hover:bg-amber-100/70"
                      : "bg-slate-50 border-slate-200/90 text-slate-700 hover:bg-slate-100/80"
                  }`}
                >
                  <svg className="w-3.5 h-3.5 text-[#0d4a3e]" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 7v10c0 2.21 3.582 4 8 4s8-1.79 8-4V7M4 7c0 2.21 3.582 4 8 4s8-1.79 8-4M4 7c0-2.21 3.582-4 8-4s8 1.79 8 4" />
                  </svg>
                  <span className="font-mono text-[11px] font-bold uppercase text-[#0d4a3e]">
                    {storageStatus.backend}
                  </span>
                  <span className="text-slate-300 hidden sm:inline">·</span>
                  <span className="text-[11px] text-slate-500 hidden sm:inline truncate max-w-[140px]">
                    {storageStatus.backend === "aws"
                      ? storageStatus.targets.bucket || "s3-policy-bucket"
                      : storageStatus.targets.sqlite_db || "local_store"}
                  </span>
                  {storageStatus.last_snapshot_id && (
                    <>
                      <span className="text-slate-300 hidden md:inline">·</span>
                      <span className="text-[10px] font-mono text-slate-400 hidden md:inline">
                        {storageStatus.last_snapshot_id.length > 16
                          ? storageStatus.last_snapshot_id.slice(0, 16) + "…"
                          : storageStatus.last_snapshot_id}
                      </span>
                    </>
                  )}
                </button>

                {showStorageDetails && (
                  <div className="absolute right-0 mt-2 w-80 sm:w-96 rounded-2xl bg-white border border-slate-200 shadow-xl p-4 z-40 text-xs space-y-3">
                    <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                      <div>
                        <p className="font-bold text-slate-900">Storage Adapter Mode (Read-Only)</p>
                        <p className="text-[11px] text-slate-400">
                          Controlled via <code className="font-mono text-[#0d4a3e]">STORAGE_BACKEND={storageStatus.backend}</code>
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setShowStorageDetails(false)}
                        className="text-slate-400 hover:text-slate-600 px-1"
                      >
                        ✕
                      </button>
                    </div>

                    <div className="space-y-1.5 bg-slate-50/80 p-2.5 rounded-xl border border-slate-100">
                      <p className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">Active Adapters</p>
                      <div className="flex justify-between text-[11px]">
                        <span className="text-slate-500 font-mono">DocumentStore</span>
                        <span className="font-semibold text-slate-800 font-mono">{storageStatus.adapters.DocumentStore}</span>
                      </div>
                      <div className="flex justify-between text-[11px]">
                        <span className="text-slate-500 font-mono">GraphSnapshotStore</span>
                        <span className="font-semibold text-slate-800 font-mono">{storageStatus.adapters.GraphSnapshotStore}</span>
                      </div>
                      <div className="flex justify-between text-[11px]">
                        <span className="text-slate-500 font-mono">MetadataAuditStore</span>
                        <span className="font-semibold text-slate-800 font-mono">{storageStatus.adapters.MetadataAuditStore}</span>
                      </div>
                    </div>

                    <div className="space-y-1 text-[11px]">
                      <p className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">Targets &amp; Last Snapshot</p>
                      {storageStatus.backend === "aws" ? (
                        <>
                          <p className="text-slate-600"><span className="text-slate-400">S3 Bucket:</span> <span className="font-mono text-slate-800">{storageStatus.targets.bucket || "—"}</span></p>
                          <p className="text-slate-600"><span className="text-slate-400">Metadata Table:</span> <span className="font-mono text-slate-800">{storageStatus.targets.metadata_table || "—"}</span></p>
                          <p className="text-slate-600"><span className="text-slate-400">Audit Table:</span> <span className="font-mono text-slate-800">{storageStatus.targets.audit_table || "—"}</span></p>
                          <p className="text-slate-600"><span className="text-slate-400">Snapshot Store:</span> <span className="font-mono text-slate-800">{storageStatus.targets.snapshot_target || "—"}</span></p>
                        </>
                      ) : (
                        <>
                          <p className="text-slate-600"><span className="text-slate-400">Directory:</span> <span className="font-mono text-slate-800">{storageStatus.targets.store_dir || "local_store"}</span></p>
                          <p className="text-slate-600"><span className="text-slate-400">Audit DB:</span> <span className="font-mono text-slate-800">{storageStatus.targets.sqlite_db || "truthguard.db"}</span></p>
                        </>
                      )}
                      <p className="text-slate-600 pt-1">
                        <span className="text-slate-400">Last Snapshot:</span>{" "}
                        <span className="font-mono font-semibold text-[#0d4a3e]">
                          {storageStatus.last_snapshot_id || "none"}
                        </span>
                        {storageStatus.snapshot_source && (
                          <span className="text-slate-400"> ({storageStatus.snapshot_source})</span>
                        )}
                      </p>
                      {storageStatus.last_snapshot_at && (
                        <p className="text-slate-500 font-mono text-[10px]">
                          Timestamp: {new Date(storageStatus.last_snapshot_at).toLocaleString()}
                        </p>
                      )}
                    </div>
                  </div>
                )}
              </div>
            )}

            {graphNodes.length > 0 && (
              <span className="hidden md:inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium bg-slate-50 border border-slate-200/80 text-slate-600 tabular-nums">
                <span className="w-1.5 h-1.5 rounded-full bg-[#0d4a3e]" />
                {graphNodes.length} policies · {graphEdges.length} links
              </span>
            )}

            <span
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium border ${
                connectionStatus === "connected"
                  ? "bg-emerald-50/90 border-emerald-200 text-emerald-800"
                  : connectionStatus === "checking"
                  ? "bg-amber-50 border-amber-200 text-amber-800"
                  : "bg-rose-50 border-rose-200 text-rose-800"
              }`}
            >
              <span
                className={`w-2 h-2 rounded-full ${
                  connectionStatus === "connected"
                    ? "bg-emerald-500"
                    : connectionStatus === "checking"
                    ? "bg-amber-500 animate-pulse"
                    : "bg-rose-500"
                }`}
              />
              {connectionStatus === "connected"
                ? "Server online"
                : connectionStatus === "checking"
                ? "Checking…"
                : "Server offline"}
            </span>

            <button
              onClick={checkConnection}
              disabled={isLoadingConnection}
              className="px-3 py-1 text-xs font-medium rounded-full border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 transition-colors shadow-sm disabled:opacity-50"
            >
              Retry
            </button>
          </div>
        </header>

        {/* ── Hero Heading ── */}
        <section className="flex flex-col md:flex-row md:items-end justify-between gap-4 pt-1">
          <div className="space-y-2">
            <div className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#0d4a3e] bg-emerald-50/80 border border-emerald-200/70 px-2.5 py-0.5 rounded-full">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-600" />
              4-Stage Verified Policy Intelligence
            </div>
            <h1 className="text-3xl sm:text-[38px] font-extrabold tracking-tight text-slate-900 leading-[1.12]">
              Ask your policies. <span className="text-[#0d4a3e]">Trace every rule.</span>
            </h1>
            <p className="text-xs sm:text-sm text-slate-500 max-w-2xl leading-relaxed">
              Upload enterprise policies, then ask any scenario. Every response is grounded in verbatim citations,
              challenged for hallucinations, and resolved across explicit supersession chains.
            </p>
          </div>
        </section>

        {/* ── Navigation Tabs ── */}
        <div className="flex border-b border-slate-200/90 gap-6">
          <button
            onClick={() => setActiveTab("ask")}
            className={`pb-3 px-1 text-xs sm:text-sm font-bold flex items-center gap-2 border-b-2 transition-all ${
              activeTab === "ask"
                ? "border-[#0d4a3e] text-[#0d4a3e]"
                : "border-transparent text-slate-400 hover:text-slate-700"
            }`}
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z" />
            </svg>
            Ask Policies &amp; Verify
          </button>

          <button
            onClick={() => setActiveTab("compare")}
            className={`pb-3 px-1 text-xs sm:text-sm font-bold flex items-center gap-2 border-b-2 transition-all ${
              activeTab === "compare"
                ? "border-[#0d4a3e] text-[#0d4a3e]"
                : "border-transparent text-slate-400 hover:text-slate-700"
            }`}
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 7h12m0 0l-4-4m4 4l-4 4m0 6H4m0 0l4 4m-4-4l4-4" />
            </svg>
            Compare Two Documents
            <span className="text-[10px] font-semibold bg-emerald-50 text-[#0d4a3e] border border-emerald-200 px-2 py-0.5 rounded-full">
              Diff Audit
            </span>
          </button>
        </div>

        {/* ── Tab Content: Ask Policies & Verify ── */}
        {activeTab === "ask" && (
          <div className="space-y-7">
        {/* ── Two Column Layout ── */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          
          {/* ── LEFT: Documents Card ── */}
          <div className="lg:col-span-4 border border-slate-200/90 rounded-2xl p-5 bg-white shadow-[0_1px_3px_rgba(15,23,42,0.03),0_8px_24px_-12px_rgba(13,74,62,0.08)] space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-[#0d4a3e]" />
                <h2 className="text-sm font-bold text-slate-900">Policy Corpus</h2>
              </div>
              <span className="text-[11px] font-semibold px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-600 tabular-nums">
                {uploadedDocs.length} docs
              </span>
            </div>

            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.txt"
              onChange={handleFileChange}
              className="hidden"
            />

            {/* Dropzone */}
            {!selectedFile ? (
              <div
                onClick={() => fileInputRef.current?.click()}
                onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
                onDragLeave={(e) => { e.preventDefault(); setIsDragging(false); }}
                onDrop={(e) => {
                  e.preventDefault();
                  setIsDragging(false);
                  if (e.dataTransfer.files?.[0]) validateAndSetFile(e.dataTransfer.files[0]);
                }}
                className={`border-2 border-dashed rounded-xl p-6 flex flex-col items-center justify-center text-center cursor-pointer transition-all ${
                  isDragging
                    ? "border-emerald-500 bg-emerald-50/70 scale-[1.01]"
                    : "border-emerald-300/80 bg-gradient-to-b from-emerald-50/40 to-white hover:border-[#0d4a3e]/60 hover:bg-emerald-50/40"
                }`}
              >
                <div className="w-10 h-10 rounded-full bg-emerald-100/80 flex items-center justify-center text-[#0d4a3e] mb-2 shadow-sm">
                  <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
                  </svg>
                </div>
                <p className="text-xs font-bold text-slate-800">Drop a policy document here</p>
                <p className="text-[11px] text-slate-400 mt-0.5 mb-3">Supports PDF &amp; plain text (.txt)</p>
                <button
                  type="button"
                  onClick={(e) => { e.stopPropagation(); fileInputRef.current?.click(); }}
                  className="px-3.5 py-1.5 text-xs font-semibold rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 shadow-sm transition-colors"
                >
                  Browse files
                </button>
              </div>
            ) : (
              <div className="p-3.5 bg-emerald-50/40 border border-emerald-200 rounded-xl space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-slate-900 truncate">{selectedFile.name}</p>
                    <p className="text-[11px] text-slate-500 tabular-nums">{(selectedFile.size / 1024).toFixed(1)} KB</p>
                  </div>
                  <button
                    onClick={handleRemoveFile}
                    disabled={isUploading}
                    className="text-slate-400 hover:text-rose-600 text-xs p-1"
                  >
                    ✕
                  </button>
                </div>
                <button
                  onClick={handleUpload}
                  disabled={isUploading}
                  className="w-full py-2 text-xs font-semibold rounded-lg bg-[#0d4a3e] hover:bg-[#09392f] text-white flex items-center justify-center gap-1.5 shadow-sm disabled:opacity-50 transition-colors"
                >
                  {isUploading ? <><Spinner size="h-3.5 w-3.5" /> Uploading &amp; indexing…</> : "Upload & Index Document"}
                </button>
              </div>
            )}

            {uploadFeedback && (
              <div
                className={`p-2.5 rounded-lg border text-[11px] font-medium leading-relaxed ${
                  uploadFeedback.type === "success"
                    ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                    : "bg-rose-50 border-rose-200 text-rose-800"
                }`}
              >
                {uploadFeedback.message}
              </div>
            )}

            {/* Uploaded Documents List */}
            {uploadedDocs.length > 0 && (() => {
              const filteredDocs = docSearch.trim()
                ? uploadedDocs.filter((d) => d.filename.toLowerCase().includes(docSearch.trim().toLowerCase()))
                : uploadedDocs;
              return (
                <div className="pt-2 border-t border-slate-100 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <p className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">
                      Indexed Corpus ({filteredDocs.length}{docSearch.trim() ? ` of ${uploadedDocs.length}` : ""})
                    </p>
                  </div>

                  {uploadedDocs.length > 6 && (
                    <div className="relative">
                      <input
                        type="text"
                        value={docSearch}
                        onChange={(e) => setDocSearch(e.target.value)}
                        placeholder="Filter documents…"
                        className="w-full text-xs pl-7 pr-6 py-1.5 rounded-lg border border-slate-200 bg-slate-50/70 placeholder-slate-400 focus:outline-none focus:bg-white focus:ring-1 focus:ring-[#0d4a3e] focus:border-[#0d4a3e]"
                      />
                      <svg className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
                      </svg>
                      {docSearch && (
                        <button
                          onClick={() => setDocSearch("")}
                          className="absolute right-2 top-1.5 text-[11px] text-slate-400 hover:text-slate-600"
                        >
                          ✕
                        </button>
                      )}
                    </div>
                  )}

                  <ul className="space-y-1 max-h-48 overflow-y-auto pr-1 custom-scrollbar">
                    {filteredDocs.map((doc, idx) => {
                      const ext = doc.filename.split(".").pop()?.toUpperCase() || "DOC";
                      const nodeId = doc.saved_filename || doc.filename;
                      const isFocused = selectedGraphNodeId === nodeId;
                      return (
                        <li key={idx}>
                          <button
                            type="button"
                            onClick={() => setSelectedGraphNodeId(nodeId)}
                            className={`w-full text-left text-xs py-1.5 px-2.5 rounded-lg border flex items-center gap-2 transition-colors ${
                              isFocused
                                ? "bg-emerald-50 border-emerald-300 text-[#0d4a3e] font-semibold"
                                : "bg-slate-50/70 border-slate-100 hover:bg-slate-100/80 text-slate-700"
                            }`}
                            title={doc.filename}
                          >
                            <span
                              className={`text-[9px] font-bold px-1.5 py-0.5 rounded uppercase flex-shrink-0 ${
                                ext === "PDF"
                                  ? "bg-emerald-100/80 text-[#0d4a3e]"
                                  : "bg-slate-200/80 text-slate-600"
                              }`}
                            >
                              {ext}
                            </span>
                            <span className="truncate">{doc.filename}</span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              );
            })()}
          </div>

          {/* ── RIGHT: Ask a Question Card ── */}
          <div className="lg:col-span-8 border border-slate-200/90 rounded-2xl p-5 sm:p-6 bg-white shadow-[0_1px_3px_rgba(15,23,42,0.03),0_8px_24px_-12px_rgba(13,74,62,0.08)] space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-[#0d4a3e]" />
                <h2 className="text-sm font-bold text-slate-900">Ask a question</h2>
              </div>

              <div className="hidden sm:flex items-center gap-1 text-[11px]">
                {(["Retrieve", "Synthesize", "Critique", "Arbitrate"] as const).map((stage, i) => (
                  <span key={stage} className="inline-flex items-center gap-1">
                    <span
                      className={`px-2 py-0.5 rounded-full font-medium transition-colors ${
                        isAsking
                          ? "bg-emerald-50 text-[#0d4a3e] border border-emerald-200 animate-pulse"
                          : askResult
                          ? "bg-emerald-50/70 text-[#0d4a3e]"
                          : "text-slate-400"
                      }`}
                    >
                      {stage}
                    </span>
                    {i < 3 && <span className="text-slate-300">→</span>}
                  </span>
                ))}
              </div>
            </div>

            {/* Input area */}
            <div className="space-y-3">
              <div className="relative">
                <textarea
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) handleAsk();
                  }}
                  rows={4}
                  placeholder="Ask about leave carry-over, RTO distance mandates, travel limits, or conflicting policy clauses..."
                  className="w-full text-sm p-4 rounded-xl border border-slate-200 bg-slate-50/40 placeholder-slate-400 focus:outline-none focus:bg-white focus:ring-2 focus:ring-[#0d4a3e]/15 focus:border-[#0d4a3e] resize-none min-h-[128px] leading-relaxed text-slate-800 transition-all"
                />
                <span className="hidden sm:block absolute bottom-2.5 right-3 text-[10px] text-slate-400 pointer-events-none">
                  Ctrl + Enter to run
                </span>
              </div>

              {/* Bottom bar with Try buttons & Submit */}
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
                <div className="flex items-center gap-1.5 flex-wrap">
                  <span className="text-[11px] font-medium text-slate-400 mr-1">Try:</span>
                  {DEMO_CASES.map((d) => (
                    <button
                      key={d.id}
                      onClick={() => {
                        setQuestion(d.question);
                        handleAsk(d.question);
                      }}
                      className="px-3 py-1.5 rounded-full border border-slate-200 bg-white hover:bg-slate-50 hover:border-slate-300 text-xs text-slate-700 flex items-center gap-1.5 transition-all font-medium shadow-sm"
                    >
                      <span className={`w-2 h-2 rounded-full ${d.dotColor}`} />
                      {d.label}
                    </button>
                  ))}
                </div>

                <button
                  onClick={() => handleAsk()}
                  disabled={isAsking || !question.trim() || connectionStatus !== "connected"}
                  className="px-5 py-2.5 rounded-xl bg-[#0d4a3e] hover:bg-[#09392f] text-white text-xs font-semibold flex items-center justify-center gap-2 transition-all shadow-sm hover:shadow disabled:opacity-50 disabled:cursor-not-allowed whitespace-nowrap self-end sm:self-auto"
                >
                  {isAsking ? (
                    <>
                      <Spinner size="h-3.5 w-3.5" /> Verifying across corpus…
                    </>
                  ) : (
                    <>
                      <span>Ask TruthGuard</span>
                      <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.2} d="M13 7l5 5m0 0l-5 5m5-5H6" />
                      </svg>
                    </>
                  )}
                </button>
              </div>
            </div>

            {/* Error Message */}
            {askError && (
              <div className="p-3.5 bg-rose-50 border border-rose-200 rounded-xl text-xs text-rose-700">
                {askError}
              </div>
            )}

            {/* Results Section: 1. Clear Answer -> 2. Citations -> 3. How TruthGuard Reached It */}
            {askResult && !isAsking && (() => {
              const rawAnswer = (askResult.final_answer || "").trim();
              const noteSplitIdx = rawAnswer.search(
                /\n\s*(?:Temporal(?:\s*&\s*Provenance)?\s*Note:|Provenance\s*Note:|Grounding\s*Note:|Note:\s*(?:The critic|One or more))/i
              );
              const directAnswer = noteSplitIdx >= 0 ? rawAnswer.slice(0, noteSplitIdx).trim() : rawAnswer;
              const provenanceNotes = noteSplitIdx >= 0 ? rawAnswer.slice(noteSplitIdx).trim() : "";

              const hasReasoningSection = Boolean(
                (askResult.outcome === "RESOLVED" && askResult.explanation) ||
                askResult.resolution_basis ||
                provenanceNotes ||
                (askResult.outcome === "ABSTAIN" && askResult.abstention_reason) ||
                askResult.conflicting_evidence.length > 0
              );

              return (
                <div className="space-y-4 pt-4 border-t border-slate-100">
                  {/* 1. Answer First (clear verdict + inline citation chips + timing) */}
                  <div
                    className={`rounded-2xl border border-l-4 p-5 space-y-3 shadow-sm ${
                      askResult.outcome === "RESOLVED"
                        ? "bg-emerald-50/55 border-emerald-200 border-l-[#0d4a3e]"
                        : askResult.outcome === "CONFLICT"
                        ? "bg-amber-50/60 border-amber-200 border-l-amber-500"
                        : "bg-slate-100/75 border-slate-300 border-l-slate-500"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <div className="flex items-center gap-2.5 flex-wrap">
                        <OutcomeBadge outcome={askResult.outcome} />
                        <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                          Verified Answer
                        </span>
                      </div>
                      <div className="flex items-center gap-1.5 flex-wrap">
                        {askLatencyMs !== null && (
                          <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-white/90 border border-slate-200 text-slate-600 tabular-nums">
                            {(askLatencyMs / 1000).toFixed(2)}s
                          </span>
                        )}
                        <span className="text-[11px] font-semibold px-2.5 py-0.5 rounded-full bg-white/90 border border-slate-200 text-slate-700">
                          Critic: {askResult.critic_status}
                        </span>
                      </div>
                    </div>

                    <div className="text-[14px] sm:text-[15px] text-slate-900 leading-relaxed font-medium whitespace-pre-wrap">
                      {renderInlineAnswer(directAnswer || askResult.explanation)}
                    </div>
                  </div>

                  {/* 2. Citations */}
                  {askResult.citations.length > 0 && (
                    <div className="bg-white border border-slate-200 rounded-2xl p-4 space-y-3">
                      <div className="flex items-center justify-between">
                        <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wider">
                          Grounded Citations ({askResult.citations.length})
                        </h3>
                      </div>
                      <ol className="space-y-2.5 text-xs">
                        {askResult.citations.map((c) => {
                          const snip = c.quoted_snippet || "";
                          const isLong = snip.length > 420;
                          const isExpanded = Boolean(expandedCitations[c.citation_id]);
                          const displaySnip = isLong && !isExpanded ? snip.slice(0, 420) + "…" : snip;
                          return (
                            <li
                              key={c.citation_id}
                              className="flex gap-3 items-start p-3 rounded-xl bg-slate-50/80 border border-slate-200/70"
                            >
                              <span className="w-5 h-5 rounded-full bg-[#0d4a3e] text-white text-[11px] font-bold flex items-center justify-center flex-shrink-0 mt-0.5">
                                {c.citation_id}
                              </span>
                              <div className="min-w-0 flex-1 space-y-1">
                                <div className="flex items-center gap-2 flex-wrap">
                                  <p className="font-bold text-slate-900">{c.document_title || c.filename}</p>
                                  {c.document_identifier && (
                                    <span className="text-[10px] font-mono font-semibold px-1.5 py-0.5 rounded bg-white border border-slate-200 text-slate-600">
                                      {c.document_identifier}
                                    </span>
                                  )}
                                  {c.effective_or_issue_date && (
                                    <span className="text-[11px] text-slate-400">
                                      · {c.effective_or_issue_date}
                                    </span>
                                  )}
                                </div>
                                {snip && (
                                  <div className="text-[11.5px] text-slate-700 italic border-l-2 border-emerald-400 pl-2.5 leading-relaxed">
                                    &ldquo;{displaySnip}&rdquo;
                                    {isLong && (
                                      <button
                                        type="button"
                                        onClick={() =>
                                          setExpandedCitations((prev) => ({
                                            ...prev,
                                            [c.citation_id]: !isExpanded,
                                          }))
                                        }
                                        className="ml-2 not-italic font-semibold text-[#0d4a3e] hover:underline"
                                      >
                                        {isExpanded ? "Show less" : "Show full clause"}
                                      </button>
                                    )}
                                  </div>
                                )}
                              </div>
                            </li>
                          );
                        })}
                      </ol>
                    </div>
                  )}

                  {/* 3. How TruthGuard Verified & Resolved This */}
                  {hasReasoningSection && (
                    <div className="bg-slate-50/80 border border-slate-200/90 rounded-2xl p-4 space-y-3">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-xs font-bold text-slate-800 uppercase tracking-wider">
                          Provenance &amp; Verification Trace
                        </h3>
                        <button
                          type="button"
                          onClick={() => setShowProvenanceDetails((v) => !v)}
                          className="text-[11px] font-semibold text-[#0d4a3e] hover:underline"
                        >
                          {showProvenanceDetails ? "Hide trace" : "View provenance trace"}
                        </button>
                      </div>

                      {askResult.outcome === "RESOLVED" && askResult.explanation && (
                        <p className="text-xs text-slate-700 leading-relaxed">
                          {askResult.explanation}
                        </p>
                      )}

                      {askResult.outcome === "ABSTAIN" && askResult.abstention_reason && (
                        <p className="text-xs text-slate-700 leading-relaxed">
                          <span className="font-semibold text-slate-800">Abstention reason: </span>
                          {askResult.abstention_reason}
                        </p>
                      )}

                      {showProvenanceDetails && (
                        <div className="space-y-2.5 pt-2 border-t border-slate-200/80">
                          {askResult.resolution_basis && (
                            <p className="text-xs text-slate-600 leading-relaxed">
                              <span className="font-semibold text-slate-700">Resolution basis: </span>
                              {formatReadableProvenance(askResult.resolution_basis)}
                            </p>
                          )}

                          {provenanceNotes && (
                            <div className="text-xs text-slate-600 leading-relaxed whitespace-pre-wrap bg-white/80 rounded-xl p-3 border border-slate-200/70">
                              {formatReadableProvenance(provenanceNotes)}
                            </div>
                          )}
                        </div>
                      )}

                      {askResult.conflicting_evidence.length > 0 && (
                        <div className="bg-amber-50 border border-amber-200 rounded-xl p-3.5 space-y-2">
                          <h4 className="text-[11px] font-bold text-amber-900 uppercase tracking-wide">
                            {askResult.outcome === "RESOLVED"
                              ? `Conflict Detected & Resolved by Chronos (${askResult.conflicting_evidence.length})`
                              : `Conflicting Evidence (${askResult.conflicting_evidence.length})`}
                          </h4>
                          <ul className="space-y-1.5 text-xs text-amber-800">
                            {askResult.conflicting_evidence.map((cf, i) => (
                              <li key={i} className="space-y-0.5">
                                {cf.issue_type && (
                                  <p className="font-semibold text-amber-900">• {cf.issue_type.replace(/_/g, " ")}</p>
                                )}
                                {(cf.description || cf.issue) && (
                                  <p className="text-amber-800">
                                    {formatReadableProvenance(cf.description || cf.issue || "")}
                                  </p>
                                )}
                                {cf.evidence && (
                                  <p className="italic text-amber-700/80">
                                    Evidence: {formatReadableProvenance(cf.evidence).slice(0, 140)}
                                  </p>
                                )}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })()}
          </div>
        </div>

        {/* ── Provenance Graph Card ── */}
        <section className="border border-slate-200/90 rounded-2xl p-5 sm:p-6 bg-white shadow-[0_1px_3px_rgba(15,23,42,0.03),0_8px_24px_-12px_rgba(13,74,62,0.08)] space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 flex-wrap">
              <span className="w-2 h-2 rounded-full bg-[#0d4a3e]" />
              <h2 className="text-sm font-bold text-slate-900">Provenance graph</h2>
              <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-600 tabular-nums">
                {graphNodes.length} documents · {graphEdges.length} links
              </span>
            </div>

            <div className="flex items-center gap-2">
              {graphNodes.length > 0 && graphEdges.length > 0 && (
                <button
                  type="button"
                  onClick={() => setShowConnectedOnly((v) => !v)}
                  className={`px-3 py-1 text-xs font-medium rounded-lg border transition-colors ${
                    showConnectedOnly
                      ? "bg-emerald-50 border-emerald-200 text-[#0d4a3e]"
                      : "bg-white border-slate-200 text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  {showConnectedOnly ? "Linked nodes only" : "Showing all nodes"}
                </button>
              )}

              <button
                onClick={handleRebuildAndRefreshGraph}
                disabled={isRebuildingGraph || isLoadingDocs}
                className="px-3.5 py-1 text-xs font-semibold rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 shadow-sm transition-colors disabled:opacity-50"
              >
                {isRebuildingGraph ? "Rebuilding…" : "Rebuild"}
              </button>
            </div>
          </div>

          {/* Graph area */}
          <div className="border border-slate-200/80 rounded-xl bg-slate-50/50 p-4 min-h-[320px] flex flex-col items-center justify-center relative overflow-hidden">
            {graphNodes.length === 0 ? (
              <div className="flex flex-col items-center justify-center text-center p-6 space-y-3">
                {/* 3 nodes connection graphic matching image */}
                <div className="flex flex-col items-center">
                  <div className="w-5 h-5 rounded-full border-2 border-emerald-600/80 bg-white" />
                  <div className="w-px h-6 border-l border-dashed border-slate-300" />
                  <div className="flex items-center gap-8 -mt-1">
                    <div className="w-5 h-5 rounded-full border-2 border-slate-300 bg-white" />
                    <div className="w-5 h-5 rounded-full border-2 border-slate-300 bg-white" />
                  </div>
                </div>

                <div className="pt-2">
                  <h3 className="text-xs font-bold text-slate-800">Your graph appears here</h3>
                  <p className="text-[11px] text-slate-400 max-w-sm text-center leading-relaxed mt-0.5">
                    Upload documents and TruthGuard will map which policies supersede, amend or conflict with each other.
                  </p>
                </div>
              </div>
            ) : (() => {
              const filteredEdges = graphEdges.filter(
                (e) => graphFilter === "ALL" || (e.relationship || e.type) === graphFilter
              );
              const connectedIds = new Set<string>();
              filteredEdges.forEach((e) => {
                connectedIds.add(e.source);
                connectedIds.add(e.target);
              });
              const visibleNodes =
                showConnectedOnly && connectedIds.size > 0
                  ? graphNodes.filter((n) => connectedIds.has(n.id) || n.id === selectedGraphNodeId)
                  : graphNodes;

              return (
                <div className="w-full space-y-3">
                  {/* Graph filters & zoom controls */}
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wide mr-1">
                        Filter:
                      </span>
                      <button
                        onClick={() => setGraphFilter("ALL")}
                        className={`px-2.5 py-1 text-[11px] font-semibold rounded-lg border transition-colors ${
                          graphFilter === "ALL"
                            ? "bg-[#0d4a3e] text-white border-[#0d4a3e]"
                            : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                        }`}
                      >
                        All ({graphEdges.length})
                      </button>
                      {(["SUPERSEDES", "AMENDS", "SAME_POLICY", "RELATED_TO"] as const).map((type) => {
                        const cfg = RELATIONSHIP_CONFIG[type];
                        const count = graphEdges.filter((e) => (e.relationship || e.type) === type).length;
                        const isActive = graphFilter === type;
                        return (
                          <button
                            key={type}
                            onClick={() => setGraphFilter(type)}
                            className={`px-2.5 py-1 text-[11px] font-semibold rounded-lg border flex items-center gap-1.5 transition-colors ${
                              isActive
                                ? `${cfg.badgeBg} ${cfg.badgeText} ${cfg.border} ring-1 ring-offset-1`
                                : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                            }`}
                          >
                            <span className="w-2 h-2 rounded-full" style={{ backgroundColor: cfg.color }} />
                            {type} ({count})
                          </button>
                        );
                      })}
                    </div>

                    <div className="flex items-center gap-1.5">
                      <div className="inline-flex items-center rounded-lg border border-slate-200 bg-white overflow-hidden shadow-sm">
                        <button
                          type="button"
                          onClick={() => setGraphZoom((z) => Math.max(0.7, Number((z - 0.15).toFixed(2))))}
                          className="px-2 py-1 text-[11px] font-bold text-slate-600 hover:bg-slate-50"
                          title="Zoom out"
                        >
                          −
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setGraphZoom(1);
                            setNodePositions(computeGraphLayout(graphNodes, graphEdges));
                          }}
                          className="px-2 py-1 text-[10px] font-semibold text-slate-600 border-x border-slate-200 hover:bg-slate-50 tabular-nums"
                          title="Reset zoom & layout"
                        >
                          {Math.round(graphZoom * 100)}%
                        </button>
                        <button
                          type="button"
                          onClick={() => setGraphZoom((z) => Math.min(1.6, Number((z + 0.15).toFixed(2))))}
                          className="px-2 py-1 text-[11px] font-bold text-slate-600 hover:bg-slate-50"
                          title="Zoom in"
                        >
                          +
                        </button>
                      </div>
                      <p className="text-[11px] text-slate-400 hidden md:block ml-1">
                        Drag nodes · Click to inspect
                      </p>
                    </div>
                  </div>

                  {/* SVG Visualizer */}
                  <div className="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-sm relative">
                    <svg
                      ref={svgRef}
                      viewBox={`${(860 - 860 / graphZoom) / 2} ${(480 - 480 / graphZoom) / 2} ${860 / graphZoom} ${480 / graphZoom}`}
                      className="w-full h-[420px] cursor-grab active:cursor-grabbing select-none"
                      onMouseMove={handleSvgMouseMove}
                      onMouseUp={handleSvgMouseUp}
                      onMouseLeave={handleSvgMouseUp}
                    >
                      <defs>
                        <pattern id="dot-grid" width="24" height="24" patternUnits="userSpaceOnUse">
                          <circle cx="2" cy="2" r="1" fill="#cbd5e1" opacity="0.55" />
                        </pattern>
                        <marker id="marker-SUPERSEDES" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                          <path d="M 0 1 L 10 5 L 0 9 z" fill="#ef4444" />
                        </marker>
                        <marker id="marker-AMENDS" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                          <path d="M 0 1 L 10 5 L 0 9 z" fill="#f59e0b" />
                        </marker>
                        <marker id="marker-SAME_POLICY" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                          <path d="M 0 1 L 10 5 L 0 9 z" fill="#10b981" />
                        </marker>
                        <marker id="marker-RELATED_TO" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                          <path d="M 0 1 L 10 5 L 0 9 z" fill="#6366f1" />
                        </marker>
                        <marker id="marker-default" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                          <path d="M 0 1 L 10 5 L 0 9 z" fill="#94a3b8" />
                        </marker>
                      </defs>

                      {/* Clean subtle dot matrix background */}
                      <rect x="-400" y="-400" width="1660" height="1280" fill="url(#dot-grid)" />

                      {/* Edges */}
                      {filteredEdges.map((e, i) => {
                        const p1 = nodePositions[e.source];
                        const p2 = nodePositions[e.target];
                        if (!p1 || !p2) return null;
                        const rel = (e.relationship || e.type || "RELATED_TO").toUpperCase();
                        const cfg = RELATIONSHIP_CONFIG[rel] || RELATIONSHIP_CONFIG.RELATED_TO;
                        const dx = p2.x - p1.x;
                        const dy = p2.y - p1.y;
                        const dist = Math.hypot(dx, dy) || 1;
                        const R = 22;
                        const ux = dx / dist;
                        const uy = dy / dist;
                        const sx = p1.x + ux * R;
                        const sy = p1.y + uy * R;
                        const tx = p2.x - ux * (R + 8);
                        const ty = p2.y - uy * (R + 8);
                        const isConnected = selectedGraphNodeId
                          ? e.source === selectedGraphNodeId || e.target === selectedGraphNodeId
                          : false;
                        const opacity = selectedGraphNodeId ? (isConnected ? 1 : 0.16) : 0.85;
                        const mx = (sx + tx) / 2;
                        const my = (sy + ty) / 2;

                        return (
                          <g key={`edge-${i}`} opacity={opacity}>
                            <line
                              x1={sx}
                              y1={sy}
                              x2={tx}
                              y2={ty}
                              stroke={cfg.color}
                              strokeWidth={isConnected ? cfg.strokeWidth + 1.5 : cfg.strokeWidth}
                              strokeDasharray={cfg.dash === "none" ? undefined : cfg.dash}
                              markerEnd={`url(#marker-${rel})`}
                            />
                            <g transform={`translate(${mx}, ${my})`}>
                              <rect x="-32" y="-7.5" width="64" height="15" rx="7.5" fill="#ffffff" stroke={cfg.color} strokeWidth="1" />
                              <text textAnchor="middle" y="3" fontSize="7" fontWeight="bold" fill={cfg.color}>
                                {rel}
                              </text>
                            </g>
                          </g>
                        );
                      })}

                      {/* Nodes */}
                      {visibleNodes.map((n) => {
                        const p = nodePositions[n.id];
                        if (!p) return null;
                        const isSelected = selectedGraphNodeId === n.id;
                        const isConnected = selectedGraphNodeId
                          ? graphEdges.some(
                              (e) =>
                                (e.source === selectedGraphNodeId && e.target === n.id) ||
                                (e.target === selectedGraphNodeId && e.source === n.id)
                            )
                          : false;
                        const isDimmed = selectedGraphNodeId ? !isSelected && !isConnected : false;
                        const hasEdges = graphEdges.some((e) => e.source === n.id || e.target === n.id);
                        const ext = (n.filename || n.id).split(".").pop()?.toUpperCase()?.slice(0, 3) || "DOC";
                        const rawName = n.original_filename || n.filename || n.id;
                        const truncatedName = rawName.length > 20 ? rawName.slice(0, 18) + "…" : rawName;

                        return (
                          <g
                            key={n.id}
                            className="cursor-pointer"
                            onMouseDown={(e) => handleNodeMouseDown(n.id, e)}
                            onClick={() => setSelectedGraphNodeId(n.id)}
                            opacity={isDimmed ? 0.3 : 1}
                          >
                            <title>{`${rawName}\nID: ${n.document_identifier || "None"}\nDate: ${n.effective_date || "Unknown"}`}</title>
                            {isSelected && (
                              <circle cx={p.x} cy={p.y} r={27} fill="#0d4a3e" fillOpacity="0.08" stroke="#0d4a3e" strokeWidth={1.75} strokeDasharray="3 2" />
                            )}
                            <circle
                              cx={p.x}
                              cy={p.y}
                              r={20}
                              fill={isSelected ? "#0d4a3e" : isConnected ? "#ecfdf5" : "#ffffff"}
                              stroke={isSelected ? "#0d4a3e" : hasEdges ? "#059669" : "#cbd5e1"}
                              strokeWidth={hasEdges ? 2 : 1.5}
                            />
                            <text
                              x={p.x}
                              y={p.y + 3.5}
                              textAnchor="middle"
                              fontSize="8.5"
                              fontWeight="800"
                              fill={isSelected ? "#ffffff" : isConnected ? "#065f46" : "#475569"}
                            >
                              {ext}
                            </text>
                            <text
                              x={p.x}
                              y={p.y + 32}
                              textAnchor="middle"
                              fontSize="9"
                              fontWeight={isSelected ? "700" : "600"}
                              fill={isSelected ? "#0d4a3e" : "#1e293b"}
                            >
                              {truncatedName}
                            </text>
                          </g>
                        );
                      })}
                    </svg>
                  </div>

                  {/* Selected Node Details Box */}
                  {(() => {
                    const selectedNode = graphNodes.find((n) => n.id === selectedGraphNodeId);
                    if (!selectedNode) return null;
                    const outgoing = graphEdges.filter((e) => e.source === selectedNode.id);
                    const incoming = graphEdges.filter((e) => e.target === selectedNode.id);
                    const name = selectedNode.original_filename || selectedNode.filename || selectedNode.id;

                    return (
                      <div className="p-4 bg-white border border-slate-200 rounded-xl shadow-sm space-y-3 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2 min-w-0">
                            <span className="w-2 h-2 rounded-full bg-[#0d4a3e] flex-shrink-0" />
                            <span className="font-bold text-slate-900 text-sm truncate">{name}</span>
                          </div>
                          <button
                            onClick={() => setSelectedGraphNodeId(null)}
                            className="text-slate-400 hover:text-slate-600 px-1"
                          >
                            ✕
                          </button>
                        </div>
                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px] bg-slate-50/80 p-3 rounded-lg border border-slate-100 text-slate-600">
                          <div><span className="text-slate-400 block text-[10px] uppercase font-semibold">ID</span> <span className="font-semibold text-slate-800">{selectedNode.document_identifier || "—"}</span></div>
                          <div><span className="text-slate-400 block text-[10px] uppercase font-semibold">Version</span> <span className="font-semibold text-slate-800">{selectedNode.version || "—"}</span></div>
                          <div><span className="text-slate-400 block text-[10px] uppercase font-semibold">Date</span> <span className="font-semibold text-slate-800">{selectedNode.effective_date || selectedNode.issue_date || "—"}</span></div>
                          <div><span className="text-slate-400 block text-[10px] uppercase font-semibold">Scope</span> <span className="font-semibold text-slate-800">{selectedNode.scope || "—"}</span></div>
                        </div>
                        {(outgoing.length > 0 || incoming.length > 0) && (
                          <div className="pt-2 border-t border-slate-100 space-y-1">
                            <p className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">Provenance Edges</p>
                            {outgoing.map((e, idx) => (
                              <p key={`o-${idx}`} className="text-[11px] text-slate-700">
                                • <strong className="text-rose-600">{e.relationship}</strong> → {formatReadableProvenance(e.target)}
                              </p>
                            ))}
                            {incoming.map((e, idx) => (
                              <p key={`i-${idx}`} className="text-[11px] text-slate-700">
                                • {formatReadableProvenance(e.source)} → <strong className="text-amber-600">{e.relationship}</strong> → THIS
                              </p>
                            ))}
                          </div>
                        )}

                        <div className="pt-2 border-t border-slate-100 flex items-center justify-end">
                          <button
                            onClick={() => {
                              setCompareDocA(selectedNode.saved_filename || selectedNode.id);
                              setActiveTab("compare");
                            }}
                            className="px-3.5 py-1.5 bg-emerald-50 text-[#0d4a3e] border border-emerald-200 rounded-lg text-xs font-semibold hover:bg-emerald-100 flex items-center gap-1.5 transition-colors shadow-sm"
                          >
                            <span>⇄</span> Compare in Two Documents Tab
                          </button>
                        </div>
                      </div>
                    );
                  })()}
                </div>
              );
            })()}
          </div>
        </section>
        </div>
        )}

        {/* ── Tab Content: Compare Two Documents ── */}
        {activeTab === "compare" && (
          <div className="space-y-6">
            
            {/* Document Selection & Control Card */}
            <div className="border border-slate-200/90 rounded-2xl p-6 bg-white shadow-[0_1px_3px_rgba(15,23,42,0.03),0_8px_24px_-12px_rgba(13,74,62,0.08)] space-y-5">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-slate-100 pb-4">
                <div>
                  <h2 className="text-base font-bold text-slate-900">Compare Two Documents</h2>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Select two uploaded policy documents to evaluate metadata, graph relationships, rule differences, and conflict resolution.
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <span className="text-xs text-slate-400 font-medium">
                    {uploadedDocs.length} documents available
                  </span>
                </div>
              </div>

              {uploadedDocs.length < 2 ? (
                <div className="p-4 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-800 space-y-2">
                  <p className="font-semibold">⚠️ Need at least two documents</p>
                  <p>
                    Please upload at least two policy documents to use the comparison tool. You can upload documents in the "Ask Policies & Verify" tab.
                  </p>
                  <button
                    onClick={() => setActiveTab("ask")}
                    className="mt-1 px-3 py-1.5 bg-amber-700 text-white rounded-lg font-medium text-xs hover:bg-amber-800 transition-colors shadow-2xs"
                  >
                    Go to Upload Tab →
                  </button>
                </div>
              ) : (
                <div className="space-y-4">
                  {/* Dropdowns Row */}
                  <div className="grid grid-cols-1 md:grid-cols-11 gap-3 items-center">
                    {/* Document A Selector */}
                    <div className="md:col-span-5 space-y-1.5">
                      <label className="block text-xs font-bold text-slate-700">
                        Document A (Reference)
                      </label>
                      <select
                        value={compareDocA}
                        onChange={(e) => setCompareDocA(e.target.value)}
                        className="w-full text-xs sm:text-sm p-3 rounded-xl border border-slate-200 bg-white focus:outline-none focus:ring-1 focus:ring-emerald-600 focus:border-emerald-600 text-slate-800 truncate"
                      >
                        {uploadedDocs.map((doc, idx) => (
                          <option key={`a-${idx}`} value={doc.saved_filename || doc.filename}>
                            {doc.filename}
                          </option>
                        ))}
                      </select>
                    </div>

                    {/* Swap Button */}
                    <div className="md:col-span-1 flex justify-center pt-5 sm:pt-4">
                      <button
                        type="button"
                        onClick={handleSwapCompareDocs}
                        title="Swap Document A and Document B"
                        className="p-2 rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-600 transition-colors shadow-2xs"
                      >
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 7h12m0 0l-4-4m4 4l-4 4m0 6H4m0 0l4 4m-4-4l4-4" />
                        </svg>
                      </button>
                    </div>

                    {/* Document B Selector */}
                    <div className="md:col-span-5 space-y-1.5">
                      <label className="block text-xs font-bold text-slate-700">
                        Document B (Comparative)
                      </label>
                      <select
                        value={compareDocB}
                        onChange={(e) => setCompareDocB(e.target.value)}
                        className="w-full text-xs sm:text-sm p-3 rounded-xl border border-slate-200 bg-white focus:outline-none focus:ring-1 focus:ring-emerald-600 focus:border-emerald-600 text-slate-800 truncate"
                      >
                        {uploadedDocs.map((doc, idx) => (
                          <option key={`b-${idx}`} value={doc.saved_filename || doc.filename}>
                            {doc.filename}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>

                  {/* Preset Pills & Action Button */}
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="text-xs text-slate-400 font-normal mr-1">Sample cases:</span>
                      <button
                        onClick={() => handleSampleCompare("supersession")}
                        className="px-3 py-1 rounded-full border border-slate-200 bg-white hover:border-slate-300 text-xs text-slate-700 flex items-center gap-1.5 transition-colors shadow-2xs"
                      >
                        <span className="w-2 h-2 rounded-full bg-emerald-500" />
                        Supersession (2022 vs 2025)
                      </button>
                      <button
                        onClick={() => handleSampleCompare("scope")}
                        className="px-3 py-1 rounded-full border border-slate-200 bg-white hover:border-slate-300 text-xs text-slate-700 flex items-center gap-1.5 transition-colors shadow-2xs"
                      >
                        <span className="w-2 h-2 rounded-full bg-amber-500" />
                        Scope Conflict (Global vs APAC)
                      </button>
                      <button
                        onClick={() => handleSampleCompare("empty")}
                        className="px-3 py-1 rounded-full border border-slate-200 bg-white hover:border-slate-300 text-xs text-slate-700 flex items-center gap-1.5 transition-colors shadow-2xs"
                      >
                        <span className="w-2 h-2 rounded-full bg-slate-400" />
                        Empty Document (Abstain)
                      </button>
                    </div>

                    <button
                      onClick={() => handleCompare()}
                      disabled={isComparing || !compareDocA || !compareDocB || connectionStatus !== "connected"}
                      className="px-6 py-2.5 rounded-xl bg-[#0d4a3e] hover:bg-[#09392f] text-white text-xs font-semibold flex items-center justify-center gap-2 transition-colors shadow-xs disabled:opacity-50 disabled:cursor-not-allowed whitespace-nowrap self-end sm:self-auto"
                    >
                      {isComparing ? (
                        <>
                          <Spinner size="h-3.5 w-3.5" /> Comparing Documents…
                        </>
                      ) : (
                        "Compare Documents"
                      )}
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Error Message */}
            {compareError && (
              <div className="p-4 bg-rose-50 border border-rose-200 rounded-xl text-xs text-rose-700">
                {compareError}
              </div>
            )}

            {/* Results Area */}
            {compareResult && !isComparing && (
              <div className="space-y-6">
                
                {/* 1. Comparison Outcome & Precedence Banner */}
                <div
                  className={`rounded-2xl border p-5 sm:p-6 space-y-4 ${
                    compareResult.outcome === "RESOLVED"
                      ? "bg-emerald-50/70 border-emerald-200"
                      : compareResult.outcome === "CONFLICT"
                      ? "bg-amber-50/70 border-amber-200"
                      : "bg-slate-100/80 border-slate-300"
                  }`}
                >
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-200/60 pb-3">
                    <div className="flex items-center gap-3 flex-wrap">
                      <OutcomeBadge outcome={compareResult.outcome} />
                      <RelationshipBadge
                        relationship={compareResult.relationship}
                        direction={compareResult.relationship_direction}
                        evidence={compareResult.relationship_evidence}
                      />
                    </div>

                    <span className="text-xs text-slate-500 font-mono">
                      {compareResult.document_a.filename} ⟷ {compareResult.document_b.filename}
                    </span>
                  </div>

                  <p className="text-xs sm:text-sm text-slate-800 leading-relaxed font-medium">
                    {compareResult.explanation}
                  </p>

                  <div className="pt-2 border-t border-slate-200/60 text-[11px] text-slate-500 flex items-start gap-1.5">
                    <span className="font-bold text-slate-600 flex-shrink-0">Audit Precedence Policy:</span>
                    <span>
                      TruthGuard strictly requires explicit evidence (such as a supersession clause or parent policy amendment link) to resolve conflicts. In the absence of explicit precedence, potential conflicts and rule differences are surfaced without speculation.
                    </span>
                  </div>
                </div>

                {/* 2. Side-by-Side Metadata & Extracted Text Cards */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                  {/* Document A */}
                  <div className="border border-slate-200 rounded-2xl p-5 bg-white space-y-4 shadow-2xs">
                    <div className="border-b border-slate-100 pb-3 space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">
                          Document A (Reference)
                        </span>
                        {compareResult.document_a.is_empty && (
                          <span className="text-[10px] font-bold text-rose-700 bg-rose-50 border border-rose-200 px-2 py-0.5 rounded-full">
                            Empty Content
                          </span>
                        )}
                      </div>
                      <h3 className="text-sm font-bold text-slate-900 truncate" title={compareResult.document_a.filename}>
                        {compareResult.document_a.metadata.document_title || compareResult.document_a.filename}
                      </h3>
                      <p className="text-[11px] text-slate-400 font-mono truncate">
                        File: {compareResult.document_a.filename}
                      </p>
                    </div>

                    {/* Metadata Grid */}
                    <div className="space-y-2">
                      <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wide block">
                        Document Metadata
                      </span>
                      <div className="grid grid-cols-2 gap-2 text-xs bg-slate-50/80 p-3 rounded-xl border border-slate-200/80">
                        <div>
                          <span className="text-[10px] font-semibold text-slate-400 block">Identifier</span>
                          <span className="font-semibold text-slate-800 break-words">
                            {compareResult.document_a.metadata.policy_or_document_identifier || "Not specified"}
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] font-semibold text-slate-400 block">Version</span>
                          <span className="font-semibold text-slate-800">
                            {compareResult.document_a.metadata.version || "Not specified"}
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] font-semibold text-slate-400 block">Effective Date</span>
                          <span className="font-semibold text-slate-800">
                            {compareResult.document_a.metadata.effective_date || "Not specified"}
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] font-semibold text-slate-400 block">Issue Date</span>
                          <span className="font-semibold text-slate-800">
                            {compareResult.document_a.metadata.issue_date || "Not specified"}
                          </span>
                        </div>
                        <div className="col-span-2">
                          <span className="text-[10px] font-semibold text-slate-400 block">Scope</span>
                          <span className="font-semibold text-slate-800">
                            {compareResult.document_a.metadata.scope || "Not specified"}
                          </span>
                        </div>
                      </div>
                    </div>

                    {/* Extracted Passages */}
                    <div className="space-y-2 pt-1">
                      <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wide block">
                        Relevant Extracted Passages ({compareResult.document_a.passages?.length || 0})
                      </span>
                      {compareResult.document_a.passages && compareResult.document_a.passages.length > 0 ? (
                        <div className="space-y-2">
                          {compareResult.document_a.passages.map((p, idx) => (
                            <div
                              key={`p-a-${idx}`}
                              className="p-3 bg-slate-50 border-l-2 border-[#0d4a3e] rounded-r-xl text-xs text-slate-700 leading-relaxed italic"
                            >
                              "{p}"
                            </div>
                          ))}
                        </div>
                      ) : (
                        <p className="text-xs text-slate-400 italic p-3 bg-slate-50 rounded-xl">
                          {compareResult.document_a.is_empty
                            ? "Document is empty. No text passages extracted."
                            : "No substantive rule passages found."}
                        </p>
                      )}
                    </div>
                  </div>

                  {/* Document B */}
                  <div className="border border-slate-200 rounded-2xl p-5 bg-white space-y-4 shadow-2xs">
                    <div className="border-b border-slate-100 pb-3 space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider">
                          Document B (Comparative)
                        </span>
                        {compareResult.document_b.is_empty && (
                          <span className="text-[10px] font-bold text-rose-700 bg-rose-50 border border-rose-200 px-2 py-0.5 rounded-full">
                            Empty Content
                          </span>
                        )}
                      </div>
                      <h3 className="text-sm font-bold text-slate-900 truncate" title={compareResult.document_b.filename}>
                        {compareResult.document_b.metadata.document_title || compareResult.document_b.filename}
                      </h3>
                      <p className="text-[11px] text-slate-400 font-mono truncate">
                        File: {compareResult.document_b.filename}
                      </p>
                    </div>

                    {/* Metadata Grid */}
                    <div className="space-y-2">
                      <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wide block">
                        Document Metadata
                      </span>
                      <div className="grid grid-cols-2 gap-2 text-xs bg-slate-50/80 p-3 rounded-xl border border-slate-200/80">
                        <div>
                          <span className="text-[10px] font-semibold text-slate-400 block">Identifier</span>
                          <span className="font-semibold text-slate-800 break-words">
                            {compareResult.document_b.metadata.policy_or_document_identifier || "Not specified"}
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] font-semibold text-slate-400 block">Version</span>
                          <span className="font-semibold text-slate-800">
                            {compareResult.document_b.metadata.version || "Not specified"}
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] font-semibold text-slate-400 block">Effective Date</span>
                          <span className="font-semibold text-slate-800">
                            {compareResult.document_b.metadata.effective_date || "Not specified"}
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] font-semibold text-slate-400 block">Issue Date</span>
                          <span className="font-semibold text-slate-800">
                            {compareResult.document_b.metadata.issue_date || "Not specified"}
                          </span>
                        </div>
                        <div className="col-span-2">
                          <span className="text-[10px] font-semibold text-slate-400 block">Scope</span>
                          <span className="font-semibold text-slate-800">
                            {compareResult.document_b.metadata.scope || "Not specified"}
                          </span>
                        </div>
                      </div>
                    </div>

                    {/* Extracted Passages */}
                    <div className="space-y-2 pt-1">
                      <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wide block">
                        Relevant Extracted Passages ({compareResult.document_b.passages?.length || 0})
                      </span>
                      {compareResult.document_b.passages && compareResult.document_b.passages.length > 0 ? (
                        <div className="space-y-2">
                          {compareResult.document_b.passages.map((p, idx) => (
                            <div
                              key={`p-b-${idx}`}
                              className="p-3 bg-slate-50 border-l-2 border-[#0d4a3e] rounded-r-xl text-xs text-slate-700 leading-relaxed italic"
                            >
                              "{p}"
                            </div>
                          ))}
                        </div>
                      ) : (
                        <p className="text-xs text-slate-400 italic p-3 bg-slate-50 rounded-xl">
                          {compareResult.document_b.is_empty
                            ? "Document is empty. No text passages extracted."
                            : "No substantive rule passages found."}
                        </p>
                      )}
                    </div>
                  </div>
                </div>

                {/* 3. Differences & Rule Analysis */}
                <div className="border border-slate-200 rounded-2xl p-5 bg-white space-y-4 shadow-2xs">
                  <div className="flex items-center justify-between">
                    <div>
                      <h3 className="text-sm font-bold text-slate-900">Differences & Rule Analysis</h3>
                      <p className="text-xs text-slate-500 mt-0.5">
                        Potentially conflicting rules and metadata discrepancies between the documents.
                      </p>
                    </div>
                    <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-slate-100 text-slate-700 border border-slate-200">
                      {compareResult.differences.length} analyzed
                    </span>
                  </div>

                  {compareResult.differences.length === 0 ? (
                    <div className="p-4 bg-slate-50 rounded-xl text-xs text-slate-500 italic text-center">
                      No differences identified between these documents.
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {compareResult.differences.map((diff, idx) => (
                        <div
                          key={`diff-${idx}`}
                          className={`rounded-xl border p-4 space-y-2.5 transition-colors ${
                            diff.is_conflicting
                              ? "bg-amber-50/60 border-amber-300"
                              : "bg-slate-50/70 border-slate-200"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2 flex-wrap">
                            <span className="text-xs font-bold text-slate-800">{diff.category}</span>
                            {diff.is_conflicting ? (
                              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-amber-100 text-amber-800 border border-amber-300">
                                <span>⚠️</span> Potential Conflict — No Explicit Precedence
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                                <span>✓</span> Resolved / Compatible
                              </span>
                            )}
                          </div>

                          <p className="text-xs text-slate-700 leading-relaxed font-normal">
                            {diff.description}
                          </p>

                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs pt-1">
                            <div className="p-2.5 rounded-lg bg-white border border-slate-200 space-y-0.5">
                              <span className="text-[10px] font-bold text-slate-400 uppercase block truncate">
                                {compareResult.document_a.filename}
                              </span>
                              <span className="text-slate-800 font-medium whitespace-pre-wrap break-words">
                                {diff.doc_a_value}
                              </span>
                            </div>
                            <div className="p-2.5 rounded-lg bg-white border border-slate-200 space-y-0.5">
                              <span className="text-[10px] font-bold text-slate-400 uppercase block truncate">
                                {compareResult.document_b.filename}
                              </span>
                              <span className="text-slate-800 font-medium whitespace-pre-wrap break-words">
                                {diff.doc_b_value}
                              </span>
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* 4. Source Filenames & Citations */}
                {compareResult.citations.length > 0 && (
                  <div className="border border-slate-200 rounded-2xl p-5 bg-white space-y-3 shadow-2xs">
                    <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wide">
                      Source Citations & Evidence ({compareResult.citations.length})
                    </h3>
                    <ol className="space-y-2.5 text-xs">
                      {compareResult.citations.map((c) => (
                        <li
                          key={`cit-${c.citation_id}`}
                          className="flex gap-3 items-start p-3 bg-slate-50 rounded-xl border border-slate-200/80"
                        >
                          <span className="w-5 h-5 rounded-full bg-emerald-100 text-emerald-800 text-[11px] font-bold flex items-center justify-center flex-shrink-0 mt-0.5">
                            {c.citation_id}
                          </span>
                          <div className="min-w-0 space-y-1">
                            <div className="flex items-center gap-2 flex-wrap">
                              <p className="font-bold text-slate-800">{c.title || c.filename}</p>
                              <span className="text-[11px] text-slate-500 font-mono">Source: {c.filename}</span>
                              {c.date && <span className="text-[11px] text-slate-400">· Date: {c.date}</span>}
                            </div>
                            {c.snippet && (
                              <p className="text-[11px] text-slate-700 italic border-l-2 border-emerald-400 pl-2 mt-1">
                                "{c.snippet}"
                              </p>
                            )}
                          </div>
                        </li>
                      ))}
                    </ol>
                  </div>
                )}

              </div>
            )}
          </div>
        )}

      </main>
    </div>
  );
}
