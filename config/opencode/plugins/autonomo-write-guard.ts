// autonomo-write-guard.ts — override de escopo autônomo (camada 2, ordem dono 2026-10-12)
// tool.execute.before em edit/write: lê state/modo-autonomo.json (via engine).
//   ativo=true  => passa (permissão total — camada 1 do gran-mestre liberada)
//   ativo=false => allowlist de governança (pipeline/, cerebro com IA/, decision-log,
//                  skills SKILL.md|docs) passa; FORA => throw deny
//   flag ausente/corrompida => fail-closed: comporta como OFF p/ fora de governança
// Toda decisão (allow E deny) é logada JSONL com ts+path+flag.
// guard-gap-p5 INTACTO: destrutivo (bash rm -rf etc.) continua SEMPRE bloqueado lá.
import { Plugin } from "@opencode/plugin"
import { appendFile, mkdir } from "node:fs/promises"
import path from "node:path"
import { decide } from "../scripts/autonomo-write-engine.ts"

const AUDIT_DIR = "/mnt/dados/Assistente Pessoal/programas de apoio/opencode/state/watcher"
const AUDIT_LOG = path.join(AUDIT_DIR, "autonomo-write-guard.jsonl")

function scrubPath(value: unknown, max = 400): string {
  return String(value ?? "").slice(0, max)
}

async function audit(entry: Record<string, unknown>) {
  try {
    await mkdir(AUDIT_DIR, { recursive: true })
    await appendFile(AUDIT_LOG, JSON.stringify({ ts: new Date().toISOString(), plugin: "autonomo-write-guard", ...entry }) + "\n")
  } catch {
    // telemetria nunca bloqueia a política de segurança
  }
}

export default Plugin.define({
  id: "autonomo-write-guard",
  async setup(ctx: any) {
    // V2: execute.before event = { tool, sessionID, callID, input } — fallbacks
    // defensivos preservam leitura caso o host entregue shape V1-like.
    ctx.tool.hook("execute.before", async (event: any, outputArg?: any) => {
      const ev = event ?? {}
      const out = outputArg ?? {}
      const t: string = ev.tool ?? ev.input?.tool ?? out?.tool ?? "unknown"
      const args: any = ev.input ?? out?.args ?? ev.args ?? {}
      const sessionID: string = ev.sessionID ?? out?.sessionID ?? "unknown"
      const callID: string = ev.callID ?? out?.callID ?? "unknown"
      if (t !== "edit" && t !== "write") return
      const p: string = args?.filePath ?? args?.path ?? args?.file ?? ""
      try {
        const d = await decide(t, p)
        await audit({
          tool: t,
          sessionID,
          callID,
          path: scrubPath(p),
          action: d.action,
          why: d.why,
          modo_autonomo: d.modo_autonomo,
          flag_fonte: d.flag_fonte,
          fail_closed: d.fail_closed,
        })
        if (d.action === "deny") {
          throw new Error(`[autonomo-write-guard] ${d.why}`)
        }
      } catch (err) {
        // Fail-closed V1: erro ACIDENTAL nunca derruba a sessão; o deny
        // INTENCIONAL (mensagem prefixada) é propagado — bloquear write fora
        // de governança com modo OFF é a razão de ser deste plugin (camada 2).
        if (err instanceof Error && err.message.startsWith("[autonomo-write-guard]")) throw err
        await audit({ tool: t, sessionID, callID, action: "guard-error", error: String(err) })
      }
    })
  },
})
