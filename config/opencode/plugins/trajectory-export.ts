import { Plugin } from "@opencode/plugin"
import { appendFile, mkdir } from "node:fs/promises"
import path from "node:path"

// Autofagia + helenização (2026-08-25): essência absorvida de
//   - dsh community `trajectory-logger` (JSONL append-only + replay)
//   - hermes-agent `trajectory_compressor.py` (trajetória como dado)
//   - MiMo-Code trajectory SQLite (fonte da verdade p/ dream/distill)
// Helenizada para o OpenCode V2 como plugin consumidor dos hooks nativos
// (ctx.tool execute.*, ctx.session prompt, ctx.permission evaluate) — zero
// mudança no core. Ativação explícita: TRAJECTORY_EXPORT=1 (inerte por padrão, PoLP).

const enabled = () => process.env.TRAJECTORY_EXPORT === "1"

export default Plugin.define({
  id: "trajectory-export",
  async setup(ctx: any) {
    if (!enabled()) return

    // V2: session.start via ctx.location.directory (fallbacks defensivos).
    const loc = ctx?.location ?? {}
    const directory = loc.directory ?? process.cwd()
    const worktree = loc.worktree ?? undefined
    const root = worktree ?? directory ?? process.cwd()
    const dir = path.join(root, ".opencode", "trajectory")
    await mkdir(dir, { recursive: true })
    const file = path.join(dir, `trajectory_${new Date().toISOString().replace(/[:.]/g, "-")}.jsonl`)
    let seq = 0

    // Fold observer-hooks 2026-10-01 (hermes-deep doc5 — contrato read-only):
    // (a) correlation_id estável por evento p/ reconstruir a execução;
    // (b) has_hook(): sem consumidor registrado da família, a serialização do
    //     payload é pulada (custo zero sem observador). Famílias:
    //     TRAJECTORY_EXPORT_TYPES="session,tool,chat,permission"; env ausente => todas.
    const sessionId = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
    const observed = new Set(
      (process.env.TRAJECTORY_EXPORT_TYPES ?? "").split(",").map(s => s.trim()).filter(Boolean),
    )
    const hasHook = (t: string) => observed.size === 0 || observed.has(t.split(".")[0])

    // Sanitização mínima: nunca exportar segredos ambientais em texto plano
    const redact = (value: unknown): unknown => {
      if (typeof value === "string") return value.replace(/(sk-[A-Za-z0-9]{8})[A-Za-z0-9]+/g, "$1***")
      return value
    }
    const write = async (type: string, data: Record<string, unknown>) => {
      if (!hasHook(type)) return // has_hook gate ANTES de emitir: custo zero sem consumidor
      const correlation_id = `${sessionId}:${seq}` // id estável por evento (ordem = seq)
      const row = JSON.stringify({ ts: new Date().toISOString(), seq: seq++, correlation_id, type, ...data })
      try {
        await appendFile(file, `${redact(row)}\n`, { encoding: "utf-8" })
      } catch {
        // CONTEXT.md: falha de retenção não pode transformar sucesso em erro (lossy success)
      }
    }

    await write("session.start", { directory, worktree })

    // Hooks apenas OBSERVAM e escrevem JSONL (fail-open — write() já engole erros).
    // V2: execute.before event = { tool, sessionID, callID, input } (input = args)
    ctx.tool.hook("execute.before", async (event: any, outputArg?: any) => {
      const ev = event ?? {}
      const out = outputArg ?? {}
      await write("tool.execute.before", {
        callID: ev.callID ?? out?.callID ?? null,
        tool: ev.tool ?? ev.input?.tool ?? out?.tool ?? null,
        args: ev.input ?? out?.args ?? ev.args ?? null,
      })
    })
    // V2: execute.after event = { tool, sessionID, callID, status, result, error }
    ctx.tool.hook("execute.after", async (event: any) => {
      const ev = event ?? {}
      await write("tool.execute.after", {
        callID: ev.callID ?? null,
        tool: ev.tool ?? ev.input?.tool ?? null,
      })
    })
    // V2: chat.message → session prompt hook
    ctx.session.hook("prompt", async (event: any) => {
      const ev = event ?? {}
      await write("chat.message", { ...ev, sessionID: ev.sessionID ?? null })
    })
    // V2: permission.ask → permission evaluate hook
    // event = { sessionID, action, resources, effect, message }
    ctx.permission.hook("evaluate", async (event: any, outputArg?: any) => {
      const ev = event ?? {}
      const out = outputArg ?? {}
      await write("permission.ask", {
        permission: ev.action ?? ev.permission ?? null,
        patterns: ev.resources ?? ev.patterns ?? null,
        status: out?.status ?? ev.status ?? ev.effect ?? null,
      })
    })
  },
})
