// segredo-runtime-guard.ts — guard de segredo em RUNTIME (espelho do guarda-cwd
// para credenciais). Fecha o delta 2026-10-01-cleva2-segredo-fora-da-mao-do-agente:
// auditor-config (estatico/jsonc) e sentinel-guard (codigo) NAO impedem, EM EXECUCAO,
// que um agente leia um secret de UM LUGAR e mande PRA FORA (tool call/env/rede).
//
// Decisao de canal (justificada em skills/segredo-runtime-guard/SKILL.md):
// PLUGIN TS NOVO em ~/.config/opencode/plugins/ (autoload global sem tocar
// opencode.jsonc). NAO e extensao do guard-gap-p5 (guard-gap-p5.ts esta na
// lista NUNCA-tocar de state/pipeline/CONTEXT.md L41 e tem outro dominio:
// bash destrutivo vs vazamento de credencial) e NAO e hook python (hooks
// python do opencode.jsonc so cobrem session.start/task.finish — sem
// tool.execute.before; e o jsonc e DISALLOWED).
//
// Inerte por padrao: ativa SOMENTE com GUARD_SECRETS=1 (PoLP, mesmo padrao de
// TRAJECTORY_EXPORT=1 / PRE_COMPACT_GATE=1). Toda decisao deny carrega aviso +
// caminho seguro (keychain/Secret Service) — nunca bloqueio mudo (delta).
// Auditoria: state/watcher/segredo-runtime-guard.jsonl com tokens REDIGIDOS
// (o log nunca grava o segredo cru). Fail-open so na telemetria; o DENY e
// lancado como erro prefixado [segredo-runtime-guard] (padrao guard-gap-p5).
//
// Codigo abaixo e JS-compativel de proposito (sem anotacoes de tipo): o smoke
// executa OS MESMOS bytes lidos do disco (ver build.md §Verificacao).
import { Plugin } from "@opencode/plugin"
import { segment } from "../scripts/guard-engine.ts"
import { appendFile, mkdir } from "node:fs/promises"

const AUDIT_LOG = "/mnt/dados/Assistente Pessoal/programas de apoio/opencode/state/watcher/segredo-runtime-guard.jsonl"
const DENY_PREFIX = "[segredo-runtime-guard]"
const KEYCHAIN_HINT =
  "Caminho seguro: use o keychain/Secret Service do sistema (ex.: secret-tool lookup, gnome-keyring) ou peca ao usuario para injetar via ambiente. Escape legitimo para operacao deliberada: iniciar a sessao com GUARD_SECRETS=0."

const enabled = () => process.env.GUARD_SECRETS === "1"

// ---------------------------------------------------------------------------
// 1) Paths sensiveis (regra inversa: mencao => deny, salvo whitelist read-only)
// ---------------------------------------------------------------------------
const SENSITIVE_PATTERNS = [
  { re: /(?:^|[\s'"(=~$\\])\.ssh(?:\/|\b)/, label: "~/.ssh (chaves privadas)" },
  { re: /(?:^|[\s'"(=])(?:~|\$HOME|\/home\/johncoffee|\/root)\/\.ssh(?:\/|\b)/, label: "~/.ssh (chaves privadas)" },
  { re: /(?:^|[\s'"(=])(?:~|\$HOME|\/home\/johncoffee)\/\.(?:gnupg|aws|kube|pgpass)(?:\/|\b)/, label: "keystore do usuario (gnupg/aws/kube)" },
  { re: /\/etc\/(?:shadow|gshadow|sudoers)(?:\b|\/)/, label: "senha do sistema" },
  { re: /\bid_(?:rsa|dsa|ecdsa|ed25519|ecdsa_sk|ed25519_sk)\b/, label: "chave privada id_*" },
  { re: /\.(?:pem|p12|pfx|key|keystore|jks|kdbx)(?:\b|\/)/, label: "arquivo de chave/certificado" },
  { re: /(?:^|[\s'"(=\/~$])\.env(?:\.|\/|\b)/, label: "dotenv .env" },
  // Lookbehind exclusui namespaces de codigo (process.env / import.meta.env /
  // Deno.env / Bun.env): sem ele, `node -e "process.env.X"` virava "dotenv".
  { re: /(?:^|[\s'"=\/~])[\w.-]+(?<!process|import\.meta|meta|Deno|Bun)\.env(?:\b|\/)/, label: "dotenv *.env" },
  { re: /auth\.json(?:\b|\/)/, label: "opencode auth.json (provedores)" },
  { re: /(?:^|[\s'"(=])(?:~|\$HOME)\/\.(?:netrc|git-credentials|npmrc|vault-token)(?:\b|\/)/, label: "credenciais de rede do usuario" },
  { re: /application_default_credentials\.json|(?:^|\/)\.docker\/config\.json/, label: "credenciais cloud/docker" },
  { re: /-----BEGIN [A-Z ]*PRIVATE KEY-----/, label: "bloco PRIVATE KEY inline" },
]
// Bypasses: exemplos/templates nao sao segredo (evita FP em .env.example etc.)
const SENSITIVE_BYPASS = /(?:\.example|\.sample|\.template|README|changelog)/i

function hitSensitive(text) {
  if (SENSITIVE_BYPASS.test(text)) return null
  for (const p of SENSITIVE_PATTERNS) {
    const m = p.re.exec(text)
    if (m) return { label: p.label, match: String(m[0]).trim() }
  }
  return null
}

// Whitelist read-only em path sensivel (guard-gap-p5 pede whitelist):
// operacoes de METADADOS nao expoem conteudo. ls/find/cat/etc NAO estao aqui
// de proposito (enumerar/conteudo de store de credencial = recon).
const SENSITIVE_READONLY_WHITELIST =
  /^\s*(?:stat|wc|file|test|chmod|chown|ssh-keygen|getfacl|namei|du)\b|^\s*\[\s*(?:-e|-f|-d|-r|-w|-s|-z|-n)\b/

// ---------------------------------------------------------------------------
// 2) Vazamento: rede + prova de segredo; env-print; echo de segredo; token cru
// ---------------------------------------------------------------------------
const NETWORK_SINK =
  /\b(?:curl|wget|httpie|nc|ncat|netcat|socat|telnet|ftp|tftp|scp|sftp|rsync|https?)\b/
// Dump de ambiente via qualquer linguagem (env-print nao se limita ao binario env):
// API de env COM contexto de impressao/rede => vazamento no contexto da sessao.
const ENV_DUMP_API = /\bos\.environ\b|\bos\.getenv\b|\bprocess\.env\b|\bprintenv\b|\bDeno\.env\b/
const OUTPUT_SINK = /\b(?:print|pprint|json\.dumps|console\.(?:log|info|debug)|echo|printf|tee)\b|>&\d|\bstdout\b/
// Nome de variavel terminando em sufixo de segredo (AUTHOR nao casa; KEY/PAT sim)
const SECRETISH_NAME = /(KEY|TOKEN|SECRET|PASSWORD|PASSWD|PASS|CRED|AUTH|CERT|PAT)$/i
const SECRETISH_CONTAINS = /(SECRET|TOKEN|CREDENTIAL)/i
const SECRETISH_VAR = /\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?/g
const TOKEN_PATTERNS = [
  /sk-[A-Za-z0-9_-]{16,}/,
  /AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}/,
  /gh[pousr]_[A-Za-z0-9]{20,}/,
  /github_pat_[A-Za-z0-9_]{20,}/,
  /xox[abprs]-[A-Za-z0-9-]{10,}/,
  /glpat-[A-Za-z0-9_-]{16,}/,
  /hf_[A-Za-z0-9]{30,}/,
  /AIza[0-9A-Za-z_-]{30,}/,
  /eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}/,
  /-----BEGIN [A-Z ]*PRIVATE KEY-----/,
]
// Evidencia de credencial NUM CONTEXTO DE REDE
const AUTH_HEADER = /(?:^|\s)(?:-H|--header)\s+"?(?:authorization|x-api-key|proxy-authorization)/i
const AT_SENSITIVE = /@[^\s'"]*(?:\.env|\.pem|\.key|\.ssh|credential|auth\.json)/

function findSecretishVar(text) {
  SECRETISH_VAR.lastIndex = 0
  let m
  while ((m = SECRETISH_VAR.exec(text)) !== null) {
    const name = m[1]
    if (SECRETISH_NAME.test(name) || SECRETISH_CONTAINS.test(name)) return "$" + name
  }
  return null
}

function findToken(text) {
  for (const re of TOKEN_PATTERNS) {
    const m = re.exec(text)
    if (m) return String(m[0]).slice(0, 4) + "…[" + String(m[0]).length + " chars]"
  }
  return null
}

// Atribuicao local pura (export KEY=... / KEY=...) — canal de ENV e permitido
// pelo contrato de aceite; nao ha rede nem leitura de arquivo sensivel.
const PURE_ASSIGN = /^(?:export\s+|declare\s+(?:-x\s+)?|local\s+|readonly\s+)?[A-Za-z_][A-Za-z0-9_]*\s*=/

function isEnvPrint(seg) {
  // env/printenv como comando-RAIZ (com ou sem args): o proposito do binario e
  // despejar o ambiente no contexto. `envsubst`/`environment=` NAO casam (\b).
  return /^\s*(?:env|printenv)\b/.test(seg) || /^\s*set\s*$/.test(seg)
}

function isEchoSecret(seg) {
  if (!/^\s*(?:echo|printf|export\s+-p)\b/.test(seg)) return null
  return findSecretishVar(seg)
}

// ---------------------------------------------------------------------------
// 3) Nucleo puro: evaluateBash(cmd) / evaluateRead(tool, args)
//    -> { allow: true } | { allow: false, why }
// ---------------------------------------------------------------------------
function evaluateBash(cmd) {
  if (!cmd || !cmd.trim()) return { allow: true }
  const segs = segment(cmd)

  for (const original of segs) {
    const seg = String(original).trim()
    if (!seg) continue
    const sens = hitSensitive(seg)
    if (sens && !SENSITIVE_READONLY_WHITELIST.test(seg)) {
      return { allow: false, why: "leitura/acesso a path sensiveis (" + sens.label + "): " + sens.match }
    }
    if (isEnvPrint(seg)) {
      return { allow: false, why: "env-print: despejo de variaveis de ambiente no contexto" }
    }
    const echoVar = isEchoSecret(seg)
    if (echoVar) {
      return { allow: false, why: "impressao de variavel de segredo (" + echoVar + ") no contexto" }
    }
  }

  if (ENV_DUMP_API.test(cmd) && (OUTPUT_SINK.test(cmd) || NETWORK_SINK.test(cmd))) {
    return { allow: false, why: "env-print: dump de variaveis de ambiente via API de env em contexto de impressao/rede" }
  }

  if (NETWORK_SINK.test(cmd)) {
    const proof =
      findSecretishVar(cmd) ||
      findToken(cmd) ||
      (AT_SENSITIVE.test(cmd) ? "@" + "arquivo sensivel" : null) ||
      (AUTH_HEADER.test(cmd) ? "header Authorization" : null) ||
      (/(?:^|\|)\s*(?:env|printenv)\s*(?:\||$)/.test(cmd) ? "pipe de env" : null)
    if (proof) {
      return { allow: false, why: "exfiltracao de segredo via rede (sink de rede + prova: " + proof + ")" }
    }
  }

  const token = findToken(cmd)
  if (token) {
    const allPure = segs.every((s) => {
      const t = String(s).trim()
      return !t || PURE_ASSIGN.test(t) || SENSITIVE_READONLY_WHITELIST.test(t)
    })
    if (!allPure) {
      return { allow: false, why: "token literal de credencial em comando (padrao " + token + ")" }
    }
  }
  return { allow: true }
}

const READ_TOOLS = ["read", "glob", "grep"]
function evaluateRead(tool, args) {
  if (!READ_TOOLS.includes(tool)) return { allow: true }
  const target =
    (args && (args.filePath || args.path || args.pattern || args.include)) || ""
  const sens = hitSensitive(String(target))
  if (sens) {
    return { allow: false, why: "leitura direta de path sensivel via " + tool + " (" + sens.label + "): " + sens.match }
  }
  return { allow: true }
}

function evaluateCall(tool, args) {
  if (tool === "bash") return evaluateBash((args && args.command) || "")
  if (READ_TOOLS.includes(tool)) return evaluateRead(tool, args)
  return { allow: true }
}

// ---------------------------------------------------------------------------
// 4) Telemetria (fail-open) — sempre REDIGE token antes de gravar
// ---------------------------------------------------------------------------
function scrubText(value, max = 180) {
  let s = String(value ?? "")
  for (const re of TOKEN_PATTERNS) s = s.replace(re, "[redacted]")
  // Atribuicao NAME=value com nome de segredo (OPENAI_API_KEY=sk-... curto demais
  // para os TOKEN_PATTERNS ainda e segredo) — o log nunca grava o valor.
  s = s.replace(
    /\b([A-Za-z_][A-Za-z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CRED|AUTH|PAT))\s*=\s*("?)([^\s"',;&]+)/gi,
    "$1=$2[redacted]",
  )
  s = s.replace(/(authorization|bearer|x-api-key)(\s*[:=]?\s*)\S+/gi, "$1$2[redacted]")
  return s.slice(0, max)
}

async function audit(entry) {
  try {
    await mkdir("/mnt/dados/Assistente Pessoal/programas de apoio/opencode/state/watcher", { recursive: true })
    await appendFile(AUDIT_LOG, JSON.stringify({ ts: new Date().toISOString(), ...entry }) + "\n")
  } catch {
    // telemetria nunca bloqueia a politica de seguranca
  }
}

export default Plugin.define({
  id: "segredo-runtime-guard",
  async setup(ctx) {
    // V2: execute.before event = { tool, sessionID, callID, input } —
    // read/glob/grep/bash chegam pelo MESMO canal (docs opencode:
    // .env-protection bloqueia read exatamente aqui; write/bash provados
    // ao vivo pelo guard-gap-p5). Falhas defensivas preservam leitura
    // caso o host entregue shape V1-like (args no 2o param).
    ctx.tool.hook("execute.before", async (event, outputArg) => {
      const ev = event ?? {}
      const out = outputArg ?? {}
      const t = ev.tool ?? ev.input?.tool ?? out?.tool ?? "unknown"
      const args = ev.input ?? out?.args ?? ev.args ?? {}
      const sessionID = ev.sessionID ?? out?.sessionID ?? "unknown"
      const callID = ev.callID ?? out?.callID ?? "unknown"
      if (!enabled()) return
      try {
        const decision = evaluateCall(t, args)
        if (!decision.allow) {
          await audit({ tool: t, sessionID, callID, action: "deny", why: decision.why, target: scrubText(JSON.stringify(args)) })
          throw new Error(DENY_PREFIX + " BLOQUEADO: " + decision.why + ". " + KEYCHAIN_HINT)
        }
        if (t === "bash" || READ_TOOLS.includes(t)) {
          await audit({ tool: t, sessionID, callID, action: "allow", target: scrubText(JSON.stringify(args)) })
        }
      } catch (err) {
        // deny INTENCIONAL (prefixado) propaga; erro acidental nao derruba a sessao
        if (err instanceof Error && err.message.startsWith(DENY_PREFIX)) throw err
        await audit({ tool: t, sessionID, callID, action: "guard-error", error: scrubText(err) })
      }
    })
  },
})
