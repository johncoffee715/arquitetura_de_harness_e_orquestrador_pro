// decision-policy.ts — compositor puro de decisões JEV + política determinística.
export type RiskTier = "low" | "medium" | "high"
export type Phase = "entry" | "tool" | "delivery"
export type DeterministicVerdict = "allow" | "deny" | "allow-gov" | "allow-r18"
export type DecisionAction = "allow" | "confirm" | "hold" | "deny"
export type Route = "simple_ok" | "faq_template" | "rag_memoria" | "tool" | "llm_gen" | "humano"

export interface JevSignal {
  available: boolean
  route?: Route
  gate?: "PASS" | "FAIL" | "HOLD"
  confidence?: number
  shadow?: boolean
  timedOut?: boolean
  error?: string
}

export interface DecisionInput {
  phase: Phase
  riskTier: RiskTier
  deterministic: { verdict: DeterministicVerdict; why: string; hard?: boolean }
  jev?: JevSignal
  thresholds?: { low: number; high: number }
}

export interface DecisionOutput {
  action: DecisionAction
  route?: Route
  gate?: "PASS" | "FAIL" | "HOLD"
  reasons: string[]
  shadow: boolean
  decisionSource: "deterministic" | "jev" | "jev-shadow" | "fallback"
  audit: boolean
  needsHuman: boolean
}

const DEFAULT_THRESHOLDS = { low: 0.4, high: 0.7 }

export function composeDecision(input: DecisionInput): DecisionOutput {
  const reasons: string[] = []
  const thresholds = input.thresholds ?? DEFAULT_THRESHOLDS
  const hard = input.deterministic.hard === true
  if (input.deterministic.verdict === "deny" && hard) {
    return { action: "deny", reasons: [`hard_deny:${input.deterministic.why}`], shadow: false, decisionSource: "deterministic", audit: true, needsHuman: false }
  }
  const jev = input.jev
  const jevAvailable = Boolean(jev?.available) && !jev?.timedOut && !jev?.error
  const shadow = jev?.shadow === true
  const source = shadow ? "jev-shadow" : jevAvailable ? "deterministic" : "fallback"
  if (jev && !jevAvailable) {
    reasons.push(jev.timedOut ? "jev_timeout" : "jev_unavailable")
    if (input.riskTier === "high") {
      reasons.push("high_risk_requires_human")
      return { action: "hold", reasons, shadow, decisionSource: "fallback", audit: true, needsHuman: true }
    }
    reasons.push("deterministic_fallback")
    return { action: "allow", reasons, shadow, decisionSource: "fallback", audit: true, needsHuman: false }
  }
  if (input.deterministic.verdict === "deny") reasons.push(`soft_deny_audit:${input.deterministic.why}`)

  if (input.phase === "entry") {
    const route = jevAvailable ? jev?.route ?? "llm_gen" : "llm_gen"
    const confidence = jev?.confidence ?? 0
    if (input.riskTier === "high") return { action: "hold", route: "humano", reasons: [...reasons, "entry_high_risk"], shadow, decisionSource: source, audit: true, needsHuman: true }
    if (jevAvailable && confidence >= thresholds.high) return { action: "allow", route, reasons: [...reasons, `jev_confidence:${confidence.toFixed(2)}`], shadow, decisionSource: shadow ? "jev-shadow" : "jev", audit: true, needsHuman: false }
    if (jevAvailable && confidence >= thresholds.low) {
      const safeRoute = route === "simple_ok" && input.riskTier !== "low" ? "rag_memoria" : route
      return { action: "allow", route: safeRoute, reasons: [...reasons, "gray_zone_route_escalated"], shadow, decisionSource: source, audit: true, needsHuman: false }
    }
    return { action: "allow", route: "llm_gen", reasons: [...reasons, "conservative_default"], shadow, decisionSource: source, audit: true, needsHuman: false }
  }

  if (input.phase === "delivery") {
    const gate = jevAvailable ? jev?.gate ?? "HOLD" : "HOLD"
    if (input.riskTier === "high" && gate !== "PASS") return { action: "hold", gate: "HOLD", reasons: [...reasons, "delivery_high_needs_pass"], shadow, decisionSource: source, audit: true, needsHuman: true }
    if (input.riskTier === "high") return { action: "allow", gate, reasons: [...reasons, "delivery_validated"], shadow, decisionSource: shadow ? "jev-shadow" : "jev", audit: true, needsHuman: false }
    if (jevAvailable && gate === "FAIL") return { action: "confirm", gate, reasons: [...reasons, "delivery_failed_needs_review"], shadow, decisionSource: shadow ? "jev-shadow" : "jev", audit: true, needsHuman: input.riskTier === "medium" }
    return { action: "allow", gate: jevAvailable ? gate : "PASS", reasons, shadow, decisionSource: source, audit: true, needsHuman: false }
  }

  if (input.riskTier === "high") {
    const confidence = jev?.confidence ?? 0
    if (!jevAvailable || confidence < thresholds.high) return { action: "hold", reasons: [...reasons, "tool_high_needs_strong_jev"], shadow, decisionSource: source, audit: true, needsHuman: true }
  }
  return { action: input.deterministic.verdict === "deny" ? "confirm" : "allow", reasons, shadow, decisionSource: source, audit: true, needsHuman: false }
}

export default composeDecision
