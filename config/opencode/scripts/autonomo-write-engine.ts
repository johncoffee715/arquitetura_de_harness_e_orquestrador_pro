// autonomo-write-engine.ts — lógica pura do override de escopo autônomo (R89)
// Ordem do dono 2026-10-12: permission edit/write libera TUDO quando modo-autonomo
// ativo; mantém deny quando OFF (fora da allowlist de governança).
// Padrão da casa: plugin fino (plugins/autonomo-write-guard.ts) + engine puro em
// scripts/ (mesmo desenho de guard-gap-p5.ts -> guard-engine.ts).
// Fail-closed: flag ausente/corrompida/campo inválido => comporta como OFF para
// paths fora da governança. Fail-open NUNCA: erro acidental nunca libera write.
import { readFile } from "node:fs/promises"

export const DEFAULT_FLAG_PATH =
  "/mnt/dados/Assistente Pessoal/programas de apoio/opencode/state/modo-autonomo.json"

// ENV override de auditoria/teste: aponta o flag file sem tocar o state de produção.
export function flagPath(): string {
  return process.env.MODO_AUTONOMO_FLAG ?? DEFAULT_FLAG_PATH
}

// Allowlist de governança (ordem dono 2026-10-12): pipeline/, vault "cerebro com IA/",
// decision-log, skills <nome>/SKILL.md|docs. Writes aqui SEMPRE passam (ON ou OFF).
const GOVERNANCE_ALLOW: RegExp[] = [
  /(^|\/)pipeline\//i, // pipeline/ (CONTEXT e artefatos do pipeline)
  /cerebro com IA\//i, // vault Obsidian
  /decision-log/i, // decision-log (dir ou *.jsonl, qualquer nível)
  /\/skills\/[^/]+\/(SKILL\.md|docs)(\/|$)/i, // skills/<nome>/SKILL.md ou skills/<nome>/docs/
]

export function isGovernancePath(p: string): boolean {
  const q = String(p ?? "")
  if (!q) return false
  return GOVERNANCE_ALLOW.some((re) => re.test(q))
}

export type AutonomoFlag = { ativo: boolean; fonte: "flag" | "fail-closed"; motivo?: string }

export async function readFlag(caminho?: string): Promise<AutonomoFlag> {
  const alvo = caminho ?? flagPath()
  try {
    const parsed = JSON.parse(await readFile(alvo, "utf8"))
    if (parsed && typeof parsed === "object" && typeof parsed.ativo === "boolean") {
      return { ativo: parsed.ativo, fonte: "flag" }
    }
    return { ativo: false, fonte: "fail-closed", motivo: "campo ativo ausente/nao-booleano" }
  } catch {
    return { ativo: false, fonte: "fail-closed", motivo: "flag ausente/corrompida" }
  }
}

export type AutonomoDecision = {
  action: "allow" | "deny"
  why: string
  modo_autonomo: boolean
  flag_fonte: "flag" | "fail-closed"
  fail_closed: boolean
}

// decide(tool, path): chamado SÓ para edit/write (o plugin filtra a tool).
export async function decide(
  tool: string,
  p: string,
  flagOverride?: AutonomoFlag,
): Promise<AutonomoDecision> {
  const flag = flagOverride ?? (await readFlag())
  if (flag.ativo) {
    return {
      action: "allow",
      why: "modo autonomo ON: permissao total (ordem dono 2026-10-12)",
      modo_autonomo: true,
      flag_fonte: flag.fonte,
      fail_closed: false,
    }
  }
  if (isGovernancePath(p)) {
    return {
      action: "allow",
      why: "modo autonomo OFF: path de governanca (allowlist)",
      modo_autonomo: false,
      flag_fonte: flag.fonte,
      fail_closed: false,
    }
  }
  return {
    action: "deny",
    why: "modo autônomo OFF: write negado (fora da allowlist de governança)",
    modo_autonomo: false,
    flag_fonte: flag.fonte,
    fail_closed: flag.fonte === "fail-closed",
  }
}
