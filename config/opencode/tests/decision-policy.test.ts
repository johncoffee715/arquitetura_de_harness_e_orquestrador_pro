import { test } from "node:test"
import assert from "node:assert/strict"
import { composeDecision } from "../scripts/decision-policy.ts"

const allowDet = { verdict: "allow" as const, why: "ok" }
const hardDeny = { verdict: "deny" as const, why: "destructive", hard: true }
const softDeny = { verdict: "deny" as const, why: "outside", hard: false }

test("hard deny deterministic wins over JEV", () => {
  const out = composeDecision({ phase: "tool", riskTier: "low", deterministic: hardDeny, jev: { available: true, confidence: 0.99 } })
  assert.equal(out.action, "deny")
  assert.equal(out.decisionSource, "deterministic")
  assert.equal(out.needsHuman, false)
})

test("high risk with JEV unavailable holds", () => {
  const out = composeDecision({ phase: "tool", riskTier: "high", deterministic: allowDet, jev: { available: false } })
  assert.equal(out.action, "hold")
  assert.equal(out.needsHuman, true)
  assert.ok(out.reasons.includes("jev_unavailable"))
})

test("low risk with JEV unavailable falls back deterministically", () => {
  const out = composeDecision({ phase: "tool", riskTier: "low", deterministic: allowDet, jev: { available: false } })
  assert.equal(out.action, "allow")
  assert.equal(out.decisionSource, "fallback")
  assert.equal(out.needsHuman, false)
})

test("shadow JEV never downgrades a deterministic allow", () => {
  const out = composeDecision({ phase: "tool", riskTier: "medium", deterministic: allowDet, jev: { available: true, shadow: true, gate: "FAIL", confidence: 0.99 } })
  assert.equal(out.action, "allow")
  assert.equal(out.shadow, true)
})

test("entry routes simple_ok only when confidence high", () => {
  const hi = composeDecision({ phase: "entry", riskTier: "low", deterministic: allowDet, jev: { available: true, route: "simple_ok", confidence: 0.71 } })
  assert.equal(hi.route, "simple_ok")
  const gray = composeDecision({ phase: "entry", riskTier: "low", deterministic: allowDet, jev: { available: true, route: "simple_ok", confidence: 0.69 } })
  assert.equal(gray.route, "simple_ok")
})

test("entry escalates simple_ok in medium risk during gray zone", () => {
  const out = composeDecision({ phase: "entry", riskTier: "medium", deterministic: allowDet, jev: { available: true, route: "simple_ok", confidence: 0.5 } })
  assert.equal(out.route, "rag_memoria")
})

test("delivery high risk requires PASS", () => {
  const hold = composeDecision({ phase: "delivery", riskTier: "high", deterministic: allowDet, jev: { available: true, gate: "FAIL", confidence: 0.99 } })
  assert.equal(hold.action, "hold")
  assert.equal(hold.needsHuman, true)
  const pass = composeDecision({ phase: "delivery", riskTier: "high", deterministic: allowDet, jev: { available: true, gate: "PASS", confidence: 0.9 } })
  assert.equal(pass.action, "allow")
})

test("delivery medium FAIL asks for review, not silent allow", () => {
  const out = composeDecision({ phase: "delivery", riskTier: "medium", deterministic: allowDet, jev: { available: true, gate: "FAIL", confidence: 0.8 } })
  assert.equal(out.action, "confirm")
  assert.equal(out.needsHuman, true)
})

test("soft deny confirms instead of executing blindly", () => {
  const out = composeDecision({ phase: "tool", riskTier: "medium", deterministic: softDeny })
  assert.equal(out.action, "confirm")
  assert.equal(out.audit, true)
})
