import { Plugin } from "@opencode/plugin"
import { appendFile, mkdir } from "node:fs/promises"
import path from "node:path"
import { verdict, isAllowedWritePath } from "../scripts/guard-engine.ts"
import { composeDecision } from "../scripts/decision-policy.ts"

const AUDIT_DIR = "/mnt/dados/Assistente Pessoal/programas de apoio/opencode/state/watcher"
const AUDIT_LOG = path.join(AUDIT_DIR, "guard-gap-p5.jsonl")
const JEV_TIMEOUT_MS = 150
const JEV_BREAKER_MS = 5 * 60_000
let jevFailures = 0
let jevBreakerUntil = 0

function scrubText(value: unknown, max = 180): string {
  return String(value ?? "")
    .replace(/sk-[A-Za-z0-9-_]{8,}/g, "sk-[redacted]")
    .replace(/Bearer\s+[A-Za-z0-9._-]{8,}/gi, "Bearer [redacted]")
    .replace(/(?:api[_-]?key|token|senha|password)\s*[:=]\s*\S+/gi, "$1=[redacted]")
    .slice(0, max)
}

function tierFor(v: { verdict: string; hard?: boolean }, tool: string): "low" | "medium" | "high" {
  if (v.hard === true) return "high"
  if (v.verdict === "deny") return "medium"
  return tool === "bash" ? "low" : "medium"
}

async function jevShadow(signal: { tool: string; payload: unknown }) {
  const now = Date.now()
  if (now < jevBreakerUntil) return { available: false, shadow: true, error: "jev_circuit_open" }
  if (process.env.JEV_POLICY_SHADOW === "0") return { available: false, shadow: true, error: "jev_shadow_explicitly_disabled" }
  const url = process.env.JEV_POLICY_URL ?? "http://127.0.0.1:9198/v1/decisions"
  let timer: ReturnType<typeof setTimeout> | undefined
  try {
    const controller = new AbortController()
    timer = setTimeout(() => controller.abort(), JEV_TIMEOUT_MS)
    const response = await fetch(url, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ state: scrubText(signal.payload, 400), questions: {} }),
      signal: controller.signal,
    })
    clearTimeout(timer)
    if (!response.ok) throw new Error(`jev_http_${response.status}`)
    await response.json().catch(() => null)
    jevFailures = 0
    return { available: true, shadow: true, confidence: 0.5 }
  } catch (err) {
    clearTimeout(timer)
    jevFailures += 1
    if (jevFailures >= 3) jevBreakerUntil = Date.now() + JEV_BREAKER_MS
    return { available: false, shadow: true, timedOut: err instanceof Error && err.name === "AbortError", error: "jev_unreachable" }
  }
}

async function audit(entry: Record<string, unknown>) {
  try {
    await mkdir(AUDIT_DIR, { recursive: true })
    await appendFile(AUDIT_LOG, JSON.stringify({ ts: new Date().toISOString(), ...entry }) + "\n")
  } catch {
    // telemetria nunca bloqueia a política de segurança
  }
}

export default Plugin.define({
  id: "guard-gap-p5",
  async setup(ctx: any) {
    // V2: execute.before event = { tool, sessionID, callID, input } — input é o
    // conjunto de args da tool (command/filePath/...). Fallbacks defensivos
    // preservam leitura caso o host entregue shape V1-like (args no 2º param).
    ctx.tool.hook("execute.before", async (event: any, outputArg?: any) => {
      const ev = event ?? {}
      const out = outputArg ?? {}
      const t: string = ev.tool ?? ev.input?.tool ?? out?.tool ?? "unknown"
      const args: any = ev.input ?? out?.args ?? ev.args ?? {}
      const sessionID: string = ev.sessionID ?? out?.sessionID ?? "unknown"
      const callID: string = ev.callID ?? out?.callID ?? "unknown"
      try {
        if (t === "bash") {
          const cmd: string = args?.command ?? ""
          const v = verdict(cmd)
          const pendingJev = { available: false, shadow: true, error: "jev_probe_pending" }
          const pol = composeDecision({
            phase: "tool",
            riskTier: tierFor(v, t),
            deterministic: { verdict: v.verdict, why: v.why, hard: v.hard },
            jev: pendingJev,
          })
          void jevShadow({ tool: t, payload: cmd }).then(async (jev) => {
            const shadowDecision = composeDecision({
              phase: "tool",
              riskTier: tierFor(v, t),
              deterministic: { verdict: v.verdict, why: v.why, hard: v.hard },
              jev,
            })
            await audit({ tool: t, sessionID, callID, cmd: scrubText(cmd), action: "jev-shadow", jev, policy: { action: shadowDecision.action, reasons: shadowDecision.reasons, source: shadowDecision.decisionSource } })
          }).catch(() => audit({ tool: t, sessionID, callID, action: "jev-shadow-error" }))
          if (pol.action === "deny") {
            await audit({ tool: t, sessionID, callID, cmd: scrubText(cmd), action: "deny", why: v.why, policy_reasons: pol.reasons?.slice(0, 4) })
            throw new Error(`[guard-gap-p5] comando destrutivo bloqueado (${v.why})`)
          }
          if (pol.action === "hold" && pol.needsHuman) {
            await audit({ tool: t, sessionID, callID, cmd: scrubText(cmd), action: "hold", why: pol.reasons?.[0] ?? "policy_hold" })
            throw new Error(`[guard-gap-p5] alto risco requer intervenção humana (${pol.reasons?.[0] ?? "policy_hold"})`)
          }
          await audit({ tool: t, sessionID, callID, cmd: scrubText(cmd), action: v.verdict === "deny" ? "allow-outside" : v.verdict, why: v.why, policy: { shadow: pol.shadow, source: pol.decisionSource } })
          return
        }
        if (t === "edit" || t === "write") {
          const p: string = args?.filePath ?? args?.path ?? args?.file ?? ""
          if (!isAllowedWritePath(p)) {
            await audit({ tool: t, sessionID, callID, path: scrubText(p), action: "allow-outside", why: "politica-2026-09-15: fora do workdir permitido sob ordem do usuario" })
            return
          }
          await audit({ tool: t, sessionID, callID, path: scrubText(p), action: "allow", policy: { shadow: true, source: "deterministic" } })
        }
      } catch (err) {
        // Fail-open V2: erro ACIDENTAL nunca derruba a sessão. Porém o
        // deny/hold INTENCIONAL do guard (mensagem prefixada) é propagado —
        // bloquear bash destrutivo é a razão de ser deste plugin (camada 2).
        if (err instanceof Error && err.message.startsWith("[guard-gap-p5]")) throw err
        await audit({ tool: t, sessionID, callID, action: "guard-error", error: scrubText(err) })
      }
    })
    // V2: execute.after event = { tool, sessionID, callID, status, result, error }
    ctx.tool.hook("execute.after", async (event: any) => {
      try {
        const ev = event ?? {}
        const t: string = ev.tool ?? ev.input?.tool ?? "unknown"
        if (["bash", "edit", "write"].includes(t)) {
          await audit({ tool: t, sessionID: ev.sessionID, callID: ev.callID, action: "after", policy: { shadow_required: true } })
        }
      } catch {
        // telemetria nunca bloqueia a política de segurança
      }
    })
  },
})
