// TRAVA DE INVARIANTE (17/10): o motor de permissao em modo autonomo.
// A ordem do dono: no modo autonomo NAO se pede permissao — a decisao e
// allow/deny, autonomo. Este teste existe porque o motor NAO TINHA NENHUM TESTE,
// e ele decide se o agente pode ou nao escrever em producao.
//
// Invariante coberto: existe um e um so caminho canonico de flag, e o
// comportamento e fail-closed (flag ausente => deny, nunca allow).
import { decide, readFlag, flagPath, DEFAULT_FLAG_PATH, isGovernancePath } from "../scripts/autonomo-write-engine.ts"
import { test } from "node:test"
import assert from "node:assert/strict"

const FORA = "/tmp/opencode/qualquer.sh"
const GOVERNANCA = "/mnt/dados/Assistente Pessoal/cerebro com IA/regras/x.md"

test("flag canonico e unico e existe", () => {
  assert.equal(flagPath(), DEFAULT_FLAG_PATH)
  assert.ok(DEFAULT_FLAG_PATH.endsWith("opencode/state/modo-autonomo.json"))
})

test("ON => allow em TODO path (nao existe gate para pedir permissao)", async () => {
  const d = await decide("write", FORA, { ativo: true, fonte: "flag" })
  assert.equal(d.action, "allow")
  assert.equal(d.modo_autonomo, true)
  assert.equal(d.fail_closed, false)
})

test("OFF => deny fora da governanca (fail-closed)", async () => {
  const d = await decide("write", FORA, { ativo: false, fonte: "flag" })
  assert.equal(d.action, "deny")
})

test("OFF => allow dentro da allowlist de governanca", async () => {
  assert.ok(isGovernancePath(GOVERNANCA))
  const d = await decide("write", GOVERNANCA, { ativo: false, fonte: "flag" })
  assert.equal(d.action, "allow")
})

test("flag AUSENTE/CORROMPIDA => deny, NUNCA allow (fail-closed real)", async () => {
  const d = await decide("write", FORA, { ativo: false, fonte: "fail-closed", motivo: "flag ausente" })
  assert.equal(d.action, "deny")
  assert.equal(d.fail_closed, true)
})

test("readFlag num caminho inexistente => ativo=false (fail-closed)", async () => {
  const f = await readFlag("/tmp/opencode/nao-existe-xyz.json")
  assert.equal(f.ativo, false)
  assert.equal(f.fonte, "fail-closed")
})

test("a decisao NUNCA e 'ask': so allow ou deny existem", async () => {
  for (const flag of [{ ativo: true, fonte: "flag" }, { ativo: false, fonte: "flag" }]) {
    const d = await decide("write", FORA, flag)
    assert.ok(["allow", "deny"].includes(d.action), `acao inesperada: ${d.action}`)
    assert.equal(typeof d.why, "string")
  }
})
