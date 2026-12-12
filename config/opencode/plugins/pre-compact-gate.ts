import { Plugin } from "@opencode/plugin"
import { appendFile, mkdir, open } from "node:fs/promises"
import path from "node:path"

// pre-compact-gate (2026-09-30, delta 2026-09-30-cjev-compactacao-classificada):
//   Compactacao de contexto deve ser decisao CLASSIFICADA (manter /
//   preservar-blocos-chave / descartar) via regra deterministica, nao resumo
//   cego do compact nativo.
//
// DECISAO hook-OU-plugin: PLUGIN TS.
//   Justificativa explicita: o opencode.jsonc observado expoe em `hooks`
//   SOMENTE `session.start` e `task.finish` — nao existe hook pre-compact /
//   session.compact exposto. Hook python fora dessas keys seria esquema
//   invalido (grant: nao tocar opencode.jsonc). O ponto de interceptacao real
//   antes da compactacao no runtime V2 e o hook de plugin
//   ctx.session.hook("context") sobre event.messages (array mutavel;
//   prova viva: plugins/context-bm25.ts). Logo, grid plugin-ts.
//
// Mecanismo 100% deterministico (zero LLM no gate):
//   cada bloco (mensagem) recebe score 0-100 por sinais regex/std e decisao
//   tipada com razao. LIMIAR NO CODIGO: SCORE_KEEP = 50 (sem gate humano).
//   Fail-safe: duvida => manter; so descarta o trivial confiante.
//   Fail-open: qualquer excecao preserva ev.messages intacto e loga gate-error.
//   Biblioteca fora do autoload: este plugin NAO entra no bloco `skills` do
//   opencode.jsonc (ativacao explicita via env, PoLP).
// Anti-padrao proibido: decisao sem log => cada bloco gera 1 linha JSONL.
//
// UPGRADE 2026-10-01 — deltas Hermes (evidence: /tmp/opencode/hefesto-mix-leva2/
// hermes-deep.json, deltas 2026-10-01-hermes-micro-compaction-amortizada,
// -protecao-mensagens-usuario e -usage-anchor-cooldown-compactacao).
//   Cada feature nova vai ATRAS DA PROPRIA FLAG e todas sao INERTES por padrao
//   (PRE_COMPACT_GATE=1 segue sendo o unico gatilho mestre):
//     PRE_COMPACT_MICRO_COMPACTION=1  absorcao INCREMENTAL: 1 batch pequeno por
//         turno (PRE_COMPACT_MICRO_BATCH, default 3) em vez de re-classificar o
//         frio inteiro — o custo e amortizado por turno (essa e a parte do
//         "amortiza custo", nao so bloqueio). Cursor recuperavel por SCAN do
//         ultimo marker no proprio JSONL (fonte de verdade = log; retomar
//         sessao nao re-examina o ja absorvido; marker guarda cursor+fp do
//         proximo candidato — fp = hash do conteudo, sobrevive ao shift de
//         indice causado pelos descartes). Telemetria occupancy_pct
//         (msgs/orcamento — proxy honesto de tokens_after/threshold, com
//         occupancy_basis declarado; o harness nao expoe tokens reais aqui).
//     PRE_COMPACT_COOLDOWN=1          cooldown ANTI-REATIVACAO de falha de
//         resumo: escada 60s -> 300s -> 900s (COOLDOWN_LADDER_S no codigo,
//         escalonamento nao muda por env), persistido por marker no JSONL
//         (restart-safe, mesmo scan do cursor); SUCESSO zera a escada.
//         Falha recente => hook loga cooldown-ativo e NAO re-tenta no turno.
//         Seam de teste: PRE_COMPACT_NOW_MS (timestamp sintetico).
//     PRE_COMPACT_PRUNE=1             fase 1 BARATA sem LLM (Hermes "phase 1"):
//         payload de ferramenta >200 chars vira stub de 1 linha ANTES da
//         classificacao/resumo. Fail-closed: parte ESTRUTURADA de tool nunca e
//         mutada (schema nao e nosso) — so logada como pulada.
//     PRE_COMPACT_PROTECT_SOURCE=1    assimetria fonte vs derivado: user
//         messages (e system fora do head) NUNCA compactados — instrucao nao e
//         reconstrutivel do trabalho que a seguiu. Head system e cauda quente
//         ja sao intocaveis por construcao (independe da flag).
//   Seams de teste: PRE_COMPACT_GATE_AUDIT (arquivo de auditoria) e
//   PRE_COMPACT_NOW_MS. Nenhuma env nova muda comportamento sem = "1".
//
// SHAPE PUBLICO INALTERADO (nao_fazer): decisoes `manter |
// preservar-blocos-chave | descartar`, log BLOCO A BLOCO + 1 linha
// `resumo-invocacao` por invocacao. Campos novos sao ADITIVOS: fase, cursor,
// fp, occupancy_pct, occupancy_basis, cooldown_s, consecutive, restante_s.
// Dependencias: NENHUMA nova (node:fs/promises + path, como ja era).

const enabled = () => process.env.PRE_COMPACT_GATE === "1"
const budget = () => Number(process.env.PRE_COMPACT_GATE_BUDGET ?? 40)
const hotTail = () => Number(process.env.PRE_COMPACT_GATE_TAIL ?? 8)

// --- features 2026-10-01 (inertes a menos que a PROPRIA env seja "1") ---
const microOn = () => process.env.PRE_COMPACT_MICRO_COMPACTION === "1"
const microBatch = () => {
  const n = Math.floor(Number(process.env.PRE_COMPACT_MICRO_BATCH ?? 3))
  return Number.isFinite(n) && n >= 1 ? n : 3
}
const pruneOn = () => process.env.PRE_COMPACT_PRUNE === "1"
const protectOn = () => process.env.PRE_COMPACT_PROTECT_SOURCE === "1"
const cooldownOn = () => process.env.PRE_COMPACT_COOLDOWN === "1"
// seam de teste: PRE_COMPACT_NOW_MS presente => relogio sintetico (production
// sem a env continua em Date.now(), byte-compativel).
const now = () => {
  const t = Number(process.env.PRE_COMPACT_NOW_MS ?? "")
  return Number.isFinite(t) && t > 0 ? t : Date.now()
}

// Limiar de decisao no codigo (~50%). Nao e env: sem gate humano.
const SCORE_KEEP = 50

// Escada de cooldown ANTI-REATIVACAO (Hermes context-compression): sumarizador
// quebrado nao re-dispara todo turno. Fixa no codigo (60s -> 300s -> 900s).
const COOLDOWN_LADDER_S = [60, 300, 900]

export function cooldownSeconds(consecutive: number): number {
  const n = Math.floor(Number(consecutive) || 1)
  const idx = Math.min(Math.max(n, 1), COOLDOWN_LADDER_S.length) - 1
  return COOLDOWN_LADDER_S[idx]
}

// Stub de 1 linha da phase 1 barata (literal do Hermes, sem LLM).
const STUB_TOOL = "[Old tool output cleared to save context space]"
// Limite do payload de tool considerado "antigo o suficiente" p/ prune (>200).
const PRUNE_MIN_CHARS = 200
// Janela de scan do JSONL p/ recuperar cursor/cooldown (fonte de verdade = log).
const SCAN_BYTES = 131072

const AUDIT_DIR = "/mnt/dados/Assistente Pessoal/programas de apoio/opencode/state/watcher"
const AUDIT_LOG = path.join(AUDIT_DIR, "pre-compact-gate.jsonl")
// seam de teste/isolamento: arquivo de auditoria sobregravavel por env.
const auditLogPath = () => process.env.PRE_COMPACT_GATE_AUDIT || AUDIT_LOG

type Decisao = "manter" | "preservar-blocos-chave" | "descartar"
type Text = { role?: string; parts?: Array<{ type: string; text?: string }> }
type Classificacao = { decisao: Decisao; score: number; razao: string }
type CooldownState = { consecutive: number; until: number; cooldown_s: number }

const textOf = (m: Text): string =>
  (m.parts ?? []).map((p) => (p.type === "text" ? p.text ?? "" : "")).join(" ")

// Fingerprint djb2 do conteudo (role + prefixo do texto): o marker do cursor
// guarda isto, nao o indice — indice desloca a cada descarte; o hash nao.
const fingerprint = (m: Text): string | null => {
  try {
    const s = (m.role ?? "unknown") + "|" + textOf(m).slice(0, 160)
    let h = 5381
    for (let i = 0; i < s.length; i++) h = ((h * 33) ^ s.charCodeAt(i)) >>> 0
    return h.toString(16)
  } catch {
    return null
  }
}

// Sinais deterministas de bloco-chave (ordens de magnitude, nao semantica).
const KEY_PATTERNS: Array<{ re: RegExp; razao: string; score: number }> = [
  { re: /(error|fail|traceback|exception|denied|blocked|abort)/i, razao: "sinal-falha-ou-bloqueio", score: 80 },
  { re: /(decis[aã]o|veredito|verdict|exit_status|gat[ei]|aprovad|rejeitad)/i, razao: "sinal-decisao-ou-veredito", score: 85 },
  { re: /([a-z0-9_./-]+\.(ts|py|json|jsonc|md|gbnf)|sha256|run-?id|task_id)/i, razao: "sinal-evidencia-ou-artefato", score: 75 },
  { re: /\?\s*$|\b(como|por ?que|qual|quando|onde)\b.{0,80}\?/i, razao: "sinal-pergunta-ou-intent", score: 65 },
  { re: /(TODO|FIXME|commit|diff|plano|spec|contrato)/i, razao: "sinal-planejamento-ou-estado", score: 60 },
  { re: /(tool|execute|permission|hook|plugin|skill)/i, razao: "sinal-operacao-de-ferramenta", score: 55 },
]

// Trivial confiante: unico candidato a descarte.
const TRIVIAL_PATTERNS: Array<{ re: RegExp; razao: string }> = [
  { re: /^\s*(ok|okay|entendido|certo|beleza|valeu|obrigad[oa]|pode reiniciar.*|zero pend[eê]ncias.?)\s*[.!]?\s*$/i, razao: "trivial-ack-curto" },
  { re: /^\s*$/ , razao: "trivial-bloco-vazio" },
]

function classify(role: string, text: string, inTail: boolean, isSystemHead: boolean): Classificacao {
  if (isSystemHead) return { decisao: "manter", score: 100, razao: "system-intocavel" }
  if (inTail) return { decisao: "manter", score: 90, razao: "cauda-quente" }
  const t = text.slice(0, 4000)
  for (const p of KEY_PATTERNS) {
    if (p.re.test(t)) return { decisao: "preservar-blocos-chave", score: p.score, razao: p.razao }
  }
  for (const p of TRIVIAL_PATTERNS) {
    if (p.re.test(t)) return { decisao: "descartar", score: 10, razao: p.razao }
  }
  if (t.length > 400) return { decisao: "preservar-blocos-chave", score: SCORE_KEEP, razao: "bloco-substancial-no-limiar" }
  // Fail-safe: duvida => manter (nunca perder contexto em silencio).
  return { decisao: "manter", score: SCORE_KEEP + 5, razao: "default-fail-safe" }
}

// Assimetria fonte vs derivado (PRE_COMPACT_PROTECT_SOURCE): instrucoes do
// usuario sao FONTE — parafrastrar "nao crie um helper novo" e exatamente como
// o agente acaba fazendo a coisa proibida 6 turnos depois. So muda a DECISAO
// quando a classificacao diria descartar; shape do log inalterado (mesmo trio).
function protectOverride(m: Text, r: Classificacao): Classificacao {
  if (!protectOn()) return r
  const role = m.role ?? "unknown"
  if ((role === "user" || role === "system") && r.decisao === "descartar") {
    return { decisao: "manter", score: 100, razao: `fonte-intocavel-${role}` }
  }
  return r
}

const isToolMsg = (m: Text): boolean =>
  m.role === "tool" || (m.parts ?? []).some((p) => p.type === "tool" || p.type === "toolResult")

// Contagem de payload: texto real + 120 por parte estruturada (estimativa de
// peso, nao de tokens — declarado como bytes no log, nunca como numero magico).
const payloadLen = (m: Text): number =>
  (m.parts ?? []).reduce((n, p) => n + (p.type === "text" ? (p.text ?? "").length : 120), 0)

// Phase 1 BARATA (sem LLM), ANTES da classificacao: payloads de ferramenta
// antigos viram stub de 1 linha. Fail-closed: parte estruturada (schema de terceiro)
// NUNCA e mutada — so logada como pulada. Retorna nº de payloads podados.
function prunePhase(msgs: Text[], from: number, to: number, sessionID: string): number {
  let podados = 0
  for (let i = from; i < to; i++) {
    const m = msgs[i]
    if (!isToolMsg(m)) continue
    const antes = payloadLen(m)
    if (antes <= PRUNE_MIN_CHARS) continue
    const parts = m.parts ?? []
    if (parts.some((p) => p.type !== "text")) {
      void audit({
        gate: "pre-compact-gate", sessionID, fase: "prune", bloco: i - from,
        razao: "prune-pulado-shape-estruturado", bytes: antes,
      })
      continue
    }
    m.parts = [{ type: "text", text: STUB_TOOL }]
    podados += 1
    void audit({
      gate: "pre-compact-gate", sessionID, fase: "prune", bloco: i - from,
      razao: "phase1-prune-payload", bytes_antes: antes, bytes_depois: STUB_TOOL.length,
    })
  }
  return podados
}

async function audit(entry: Record<string, unknown>) {
  try {
    const log = auditLogPath()
    await mkdir(path.dirname(log), { recursive: true })
    await appendFile(log, JSON.stringify({ ts: new Date(now()).toISOString(), ...entry }) + "\n")
  } catch {
    // telemetria nunca bloqueia o gate
  }
}

// Fonte de verdade do estado = o proprio JSONL (mesmo principio do transcript
// do Hermes): le so a CALDA (SCAN_BYTES) e pega a ULTIMA linha da fase com o
// campo numerico exigido (marker incompleto/partial-line e ignorado).
async function scanLastMarker(sessionID: string, fase: string, campo: string): Promise<Record<string, any> | null> {
  try {
    const fh = await open(auditLogPath(), "r")
    try {
      const st = await fh.stat()
      const size = Number(st.size)
      if (!Number.isFinite(size) || size <= 0) return null
      const len = Math.min(size, SCAN_BYTES)
      const buf = new Uint8Array(len)
      await fh.read(buf, 0, len, size - len)
      const lines = new TextDecoder().decode(buf).split("\n")
      for (let i = lines.length - 1; i >= 0; i--) {
        const ln = lines[i].trim()
        if (!ln) continue
        let o: any
        try { o = JSON.parse(ln) } catch { continue }
        if (o && o.gate === "pre-compact-gate" && o.fase === fase && o.sessionID === sessionID && typeof o[campo] === "number") {
          return o
        }
      }
      return null
    } finally {
      await fh.close()
    }
  } catch {
    // sem arquivo (primeira execucao) ou I/O ruim => estado vazio (fail-open)
    return null
  }
}

async function readCooldownState(sessionID: string): Promise<CooldownState | null> {
  const m = await scanLastMarker(sessionID, "cooldown", "until")
  if (!m) return null
  return {
    consecutive: Number(m.consecutive ?? 0) || 0,
    until: Number(m.until ?? 0) || 0,
    cooldown_s: Number(m.cooldown_s ?? 0) || 0,
  }
}

export default Plugin.define({
  id: "pre-compact-gate",
  async setup(ctx: any) {
    if (!enabled()) return
    // V2: event = { sessionID, agent, model, system, messages, tools, options }
    // Dispara sempre que o opencode monta o contexto — i.e. imediatamente
    // antes de qualquer compactacao/resumo nativo consumir as mensagens.
    ctx.session.hook("context", async (event: any) => {
      const started = Date.now()
      const ev = event ?? {}
      const sessionID = (ev.sessionID as string) ?? "unknown"
      // Estado de cooldown lido no inicio (p/ armar na falha sem rescansar).
      let cState: CooldownState | null = null
      try {
        const msgs = ev.messages as unknown as Text[]
        const limit = budget()
        if (!Array.isArray(msgs) || msgs.length <= limit) return

        // 1) Cooldown ANTI-REATIVACAO (flag): falha recente de resumo =>
        //    nao re-classifica/re-escreve o historico neste turno.
        if (cooldownOn()) {
          cState = await readCooldownState(sessionID)
          if (cState && now() < cState.until) {
            await audit({
              gate: "pre-compact-gate", sessionID, fase: "cooldown",
              decisao: "manter", razao: "cooldown-ativo",
              consecutive: cState.consecutive, cooldown_s: cState.cooldown_s,
              restante_s: Math.ceil((cState.until - now()) / 1000),
            })
            return
          }
        }

        const head = msgs[0]?.role === "system" ? [msgs[0]] : []
        const body = head.length ? msgs.slice(1) : msgs
        const tailStart = Math.max(0, body.length - hotTail())
        // Indices ABSOLUTOS: frio = [coldFrom, coldTo), cauda = [coldTo, ...)
        const coldFrom = head.length
        const coldTo = head.length + tailStart
        const cold = msgs.slice(coldFrom, coldTo)
        const tail = msgs.slice(coldTo)
        const occ = (n: number) => Math.round((n / limit) * 1000) / 10

        if (microOn()) {
          // 2) MICRO-COMPACTION (flag): absorve 1 batch pequeno por turno a partir
          //    do cursor (recuperado por scan do ultimo marker no JSONL) em vez
          //    de re-classificar o frio inteiro — custo amortizado por turno.
          if (pruneOn()) prunePhase(msgs, coldFrom, coldTo, sessionID)
          const marker = await scanLastMarker(sessionID, "micro", "cursor")
          let cursor = coldFrom
          if (marker && typeof marker.cursor === "number") {
            const alvo = typeof marker.fp === "string" ? marker.fp : null
            let achou = -1
            if (alvo) {
              for (let i = coldFrom; i < coldTo; i++) {
                if (fingerprint(msgs[i]) === alvo) { achou = i; break }
              }
            }
            cursor = achou >= 0 ? achou : Math.min(Math.max(marker.cursor, coldFrom), coldTo)
          }
          const upto = Math.min(cursor + microBatch(), coldTo)
          const descartes = new Set<number>()
          let examinados = 0
          let descartados = 0
          for (let i = cursor; i < upto; i++) {
            const m = msgs[i]
            const r = protectOverride(m, classify(m.role ?? "unknown", textOf(m), false, false))
            examinados += 1
            // Decision log BLOCO A BLOCO (await: ordem do JSONL = ordem do lote).
            await audit({
              gate: "pre-compact-gate", sessionID, fase: "micro",
              bloco: i - coldFrom, role: m.role ?? "unknown",
              decisao: r.decisao, score: r.score, limiar: SCORE_KEEP,
              razao: r.razao, bytes: textOf(m).length,
            })
            if (r.decisao === "descartar" && r.score < SCORE_KEEP) {
              descartes.add(i)
              descartados += 1
            }
          }
          const prox = upto
          const proxFp = prox < coldTo ? fingerprint(msgs[prox]) : null
          const out = msgs.filter((_, i) => !descartes.has(i))
          ev.messages = out
          // Marker = a MESMA linha resumo (decisao inalterada) + campos aditivos
          // cursor/fp/occupancy — consumidor legado que lê resumo-invocacao segue
          // funcionando; o scan do prox turno acha cursor numerico.
          await audit({
            gate: "pre-compact-gate", sessionID, fase: "micro",
            decisao: "resumo-invocacao",
            razao: `micro cursor=${cursor} examinados=${examinados} descartados=${descartados} frio_total=${cold.length} cursor_prox=${prox}`,
            cursor: prox, fp: proxFp,
            occupancy_pct: occ(out.length), occupancy_basis: "msgs/orcamento",
            ms: Date.now() - started,
          })
        } else {
          // 3) Caminho LOTE (o original — byte-compativel quando as flags sao inertes).
          if (pruneOn()) prunePhase(msgs, coldFrom, coldTo, sessionID)
          const kept: Text[] = []
          let descartados = 0
          cold.forEach((m, i) => {
            const r = protectOverride(m, classify(m.role ?? "unknown", textOf(m), false, false))
            // Decision log BLOCO A BLOCO (anti-padrao: hook discreto sem log).
            void audit({
              gate: "pre-compact-gate",
              sessionID,
              bloco: i,
              role: m.role ?? "unknown",
              decisao: r.decisao,
              score: r.score,
              limiar: SCORE_KEEP,
              razao: r.razao,
              bytes: textOf(m).length,
            })
            if (r.decisao === "descartar" && r.score < SCORE_KEEP) {
              descartados += 1
              return
            }
            kept.push(m)
          })
          // Piso fail-safe: nunca esvaziar o frio por inteiro.
          if (kept.length === 0 && cold.length > 0) {
            kept.push(cold[cold.length - 1])
            void audit({ gate: "pre-compact-gate", sessionID, decisao: "manter", score: SCORE_KEEP, razao: "piso-fail-safe-ultimo-frio", bloco: cold.length - 1 })
          }
          // Razoes tambem para o que e mantido por construction (head/tail).
          // occupancy_pct = aditivo (msgs projetadas / orcamento).
          void audit({
            gate: "pre-compact-gate",
            sessionID,
            decisao: "resumo-invocacao",
            razao: `frio=${cold.length} mantidos=${kept.length} descartados=${descartados} cauda=${tail.length} head=${head.length}`,
            occupancy_pct: occ(head.length + kept.length + tail.length),
            occupancy_basis: "msgs/orcamento",
            ms: Date.now() - started,
          })

          ev.messages = [...head, ...kept, ...tail]
        }

        // 4) SUCESSO com escada armada => zera (prox falha volta p/ 60s).
        if (cooldownOn() && cState && cState.consecutive > 0) {
          await audit({
            gate: "pre-compact-gate", sessionID, fase: "cooldown",
            decisao: "manter", razao: "cooldown-reset",
            consecutive: 0, cooldown_s: 0, until: 0,
          })
        }
      } catch (err) {
        // Fail-open: erro acidental nunca derruba a sessao nem perde contexto.
        // Cooldown (flag): persiste a escada 60/300/900 por marker no JSONL.
        if (cooldownOn()) {
          try {
            const consec = (cState?.consecutive ?? 0) + 1
            const cs = cooldownSeconds(consec)
            const until = now() + cs * 1000
            await audit({
              gate: "pre-compact-gate", sessionID, fase: "cooldown",
              decisao: "manter", razao: "cooldown-armado",
              consecutive: consec, cooldown_s: cs, until,
              until_iso: new Date(until).toISOString(),
              motivo: String(err).slice(0, 120),
            })
          } catch { /* telemetry nunca falha o gate */ }
        }
        try {
          await audit({ gate: "pre-compact-gate", sessionID, decisao: "gate-error", razao: String(err).slice(0, 180) })
        } catch { /* noop */ }
      }
    })
  },
})
