// guard-engine.ts — lógica pura e testável do guard-gap-p5 (sem dependências de runtime).
export type Verdict = "allow" | "deny" | "allow-gov" | "allow-r18"
export interface Rule { re: RegExp; label: string; govAware?: boolean; destGroup?: number; hardDeny?: boolean }

export function unescapePath(p: string): string {
  return p.replace(/\\(.)/g, "$1")
}

// Segmentação quote-aware: separadores operam só fora de aspas simples/duplas.
export function segment(cmd: string): string[] {
  const out: string[] = []
  let cur = ""
  let quote: "'" | '"' | null = null
  let escaped = false
  for (let i = 0; i < cmd.length; i++) {
    const ch = cmd[i]
    const next = cmd[i + 1]
    if (escaped) { cur += ch; escaped = false; continue }
    if (ch === "\\") { cur += ch; escaped = true; continue }
    if (quote) { cur += ch; if (ch === quote) quote = null; continue }
    if (ch === "'" || ch === '"') { quote = ch; cur += ch; continue }
    if (ch === ";" || ch === "|") { if (cur.trim()) out.push(cur.trim()); cur = ""; continue }
    if (ch === "&" && next === "&") { if (cur.trim()) out.push(cur.trim()); cur = ""; i++; continue }
    cur += ch
  }
  if (cur.trim()) out.push(cur.trim())
  return out
}

const WRAPPER_RE = /^(?:sudo|env|nohup|pkexec|eval|xargs|setsid)\s+|^timeout\s+(?:--?\S+\s+)*\d+(?:\.\d+)?[smh]?\s*/

function normalizeSegment(seg: string): string {
  let s = seg.trim()
  for (;;) {
    const next = s.replace(WRAPPER_RE, "")
    if (next === s) {
      const q = s.trim()
      if ((q.startsWith('"') && q.endsWith('"')) || (q.startsWith("'") && q.endsWith("'"))) return q.slice(1, -1).trim()
      return next
    }
    s = next
  }
}

function hasDestructiveSubstitution(seg: string): boolean {
  return /(?:\$\([^)]*(?:rm|unlink|find\s+[^)]*--?delete|shred|truncate|dd\s+of=)[^)]*\)|`[^`]*(?:rm|unlink|find\s+[^`]*--?delete|shred|truncate|dd\s+of=)[^`]*`)/.test(seg)
}

export const LEGIT_DESTRUCTIVE: Rule[] = [
  { re: /^\s*git\s+reset\s+--hard\s+\S+\s*$/, label: "rollback R18" },
]

export const DESTRUCTIVE_PATTERNS: Rule[] = [
  { re: /^\s*python3\s+-c\b.*\b(shutil\.rmtree|os\.remove|os\.unlink|pathlib.*unlink)\b.*/, label: "python3 -c destrutivo (bypass)", hardDeny: true },
  { re: /^\s*rm\s+(?:-\S*(?:r|R|f|F)\S*)\b.*/, label: "rm recursivo/forçado", hardDeny: true },
  { re: /^\s*unlink\s+.*/, label: "unlink de arquivo", hardDeny: true },
  { re: /^\s*find\b.*\s-delete\b.*/, label: "find -delete", hardDeny: true },
  { re: /^\s*shred\b.*\s-u\b.*|^\s*shred\s+.*\/dev\/null\s+.*/, label: "shred destrutivo", hardDeny: true },
  { re: /^\s*(?:cp|mv)\s+(?:\/dev\/null\s+\S+|\S+\s+\/dev\/null)(?:\s|$).*/i, label: "cp/mv com /dev/null destrutivo", hardDeny: true },
  { re: /^\s*git\s+clean\s+(?:-[a-zA-Z]*[fd]|--force|-fdx)\b.*/, label: "git clean (delete worktree)", hardDeny: true },
  { re: /^\s*git\s+checkout\s+(?:--\s+\S+|HEAD\s+--\s+\S+).*/, label: "git checkout descartando paths", hardDeny: true },
  { re: /^\s*git\s+restore\s+\S+.*/, label: "git restore descarta mudancas", hardDeny: true },
  { re: /^\s*git\s+reset\s+--hard\s*$/, label: "git reset --hard SEM SHA", hardDeny: true },
  { re: /^\s*git\s+reset\s+--hard\s+\S+\s+--\s+.+$/, label: "git reset --hard com path", hardDeny: true },
  { re: /^\s*git\s+reset\s+(?!--hard\b).*/, label: "git reset não-hard", hardDeny: true },
  { re: /^\s*git\s+stash\s+clear\b.*/, label: "git stash clear", hardDeny: true },
  { re: /^\s*git\s+branch\s+-D\s+.*/, label: "git branch -D", hardDeny: true },
  { re: /^\s*truncate\s+.*/, label: "truncate (zerar arquivo)", hardDeny: true },
  { re: /^\s*dd\s+of=.*/, label: "dd of= (zerar bloco)", hardDeny: true },
  { re: /^\s*rsync\b.*--delete\b.*/, label: "rsync --delete", hardDeny: true },
  { re: /^\s*(sed|perl|python3)\s+-i\b(?:.*?\s+)?((?:"[^"]*")|(?:'[^']*')|(?:\\.|\S)+)\s*$/, label: "edição in-place", govAware: true, destGroup: 2 },
  { re: /^\s*tee\s+(?:.*\s)?((?:"[^"]*")|(?:'[^']*')|(?:\\.|\S)+)\s*$/, label: "tee p/ arquivo", govAware: true },
  { re: /^\s*(cat|echo|printf)\b.*(>>?|>)\s+((?:"[^"]*")|(?:'[^']*')|(?:\\.|\S)+)\s*.*/, label: "redirecionamento p/ arquivo", govAware: true, destGroup: 3 },
  { re: /^\s*(cp|mv)\s+.*\.(py|js|ts|rs|go|c|cpp|h|json|jsonc|md|sh)\s+.*(src|lib|app|packages|test)/, label: "cp/mv sobre árvore de código" },
  { re: /^\s*(sh|bash|zsh)\s+-c\b.*\b(rm|mv|dd|truncate|tee|sed\s+-i|git\s+clean|git\s+checkout\s+--|git\s+restore)\b.*/, label: "shell -c destrutivo (bypass)", hardDeny: true },
]

export const THIRD_PARTY_ROOTS: RegExp[] = [
  /^\/mnt\/dados\/Assistente Pessoal\/programas de apoio\/opencode\/(repos|cactus-build|llama\.cpp|cache)(\/|$)/,
  /^\/mnt\/dados\/Assistente Pessoal\/(projetos|tranqueiras)(\/|$)/,
]
export const HARNESS_OP_ROOTS: RegExp[] = [
  /^\/mnt\/dados\/Assistente Pessoal\/programas de apoio\/opencode\/(scripts|tools|tests|state|bin|templates|data)(\/|$)/,
]
export const GLOBAL_CFG_ROOTS: RegExp[] = [
  /^\/home\/johncoffee\/\.opencode(\/|$)/,
  /^\/home\/johncoffee\/\.config\/opencode(\/|$)/,
]
export function isGovPath(p: string): boolean {
  const q = unescapePath(p)
  return (
    q.startsWith("CONTEXT.md") ||
    /CONTEXT\.md$/.test(q) ||
    /decision-log/.test(q) ||
    /cerebro com IA/.test(q) ||
    /opencode\/config\/opencode($|\/)/.test(q) ||
    /state\/watcher/.test(q)
  )
}
export function isSandboxTmp(p: string): boolean {
  const q = unescapePath(p)
  return q.startsWith("/tmp/opencode/") || q.startsWith("/tmp/opencode")
}
export function isAllowedWritePath(p: string): boolean {
  const q = unescapePath(p)
  for (const re of THIRD_PARTY_ROOTS) if (re.test(q)) return false
  if (isGovPath(q) || isSandboxTmp(q)) return true
  for (const re of HARNESS_OP_ROOTS) if (re.test(q)) return true
  for (const re of GLOBAL_CFG_ROOTS) if (re.test(q)) return true
  return false
}

export function verdict(cmd: string): { verdict: Verdict; why: string; dest?: string; hard?: boolean } {
  const segs = segment(cmd)
  for (const original of segs) {
    if (hasDestructiveSubstitution(original)) {
      return { verdict: "deny", why: "substituição de comando destrutiva", hard: true }
    }
    const seg = normalizeSegment(original)
    for (const r of LEGIT_DESTRUCTIVE) {
      if (r.re.test(seg)) return { verdict: "allow-r18", why: r.label }
    }
    for (const r of DESTRUCTIVE_PATTERNS) {
      const m = r.re.exec(seg)
      if (m) {
        const dest = unescapePath((m[r.destGroup ?? 1] ?? "").replace(/^["']|["']$/g, ""))
        if (r.govAware && dest && isAllowedWritePath(dest)) {
          return { verdict: "allow-gov", why: "escopo governado (harness/global/sandbox)", dest }
        }
        return { verdict: "deny", why: r.label, dest, hard: r.hardDeny === true }
      }
    }
  }
  return { verdict: "allow", why: "não-destrutivo" }
}
