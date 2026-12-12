// tracer.js — Trajectory Tracing (helenização dsh · R44)
// Log JSONL estruturado de cada chamada de ferramenta: tool, duração, tamanho,
// sucesso/falha, agente/modelo. NUNCA registra payload completo (privacidade+janela).
// OpenCode V2 (>= 2.0.16): entrypoint `export default Plugin.define({ id, setup(ctx) })`.
import { Plugin } from "@opencode/plugin";

const starts = new Map();

export default Plugin.define({
  id: "tracer",
  async setup(ctx) {
    const stateDir =
      (process.env.XDG_STATE_HOME || "/tmp") + "/watcher";
    try {
      const fs = await import("fs");
      fs.mkdirSync(stateDir, { recursive: true });
    } catch {}

    const file = () => `${stateDir}/trajectory.jsonl`;

    // V2: execute.before event = { tool, sessionID, callID, input }
    ctx.tool.hook("execute.before", async (event) => {
      const ev = event ?? {};
      const callID = ev.callID ?? "unknown";
      starts.set(callID, {
        ts: Date.now(),
        tool: ev.tool ?? ev.input?.tool ?? "unknown",
        session: ev.sessionID ?? "unknown",
      });
    });

    // V2: execute.after event = { tool, sessionID, callID, status, result, error }
    ctx.tool.hook("execute.after", async (event) => {
      const ev = event ?? {};
      const callID = ev.callID ?? "unknown";
      const tool = ev.tool ?? ev.input?.tool ?? "unknown";
      const st = starts.get(callID) || { ts: Date.now(), tool, session: ev.sessionID ?? "unknown" };
      starts.delete(callID);
      let outLen = 0;
      try {
        const out = ev.result ?? ev.output ?? "";
        outLen = typeof out === "string" ? out.length : JSON.stringify(out ?? "").length;
      } catch {}
      const entry = {
        ts: new Date().toISOString(),
        tool,
        session: ev.sessionID ?? "unknown",
        callID: String(callID).slice(0, 8),
        dur_ms: Date.now() - st.ts,
        out_bytes: outLen,
        status: ev.status ?? null,
        title: String(ev.title ?? ev.result?.title ?? "").slice(0, 120),
        // V2: erro vem em event.error (+ status:"error"); legacy metadata.error como fallback
        error: ev.error
          ? String(ev.error).slice(0, 200)
          : ev.result?.metadata?.error
            ? String(ev.result.metadata.error).slice(0, 200)
            : null,
      };
      try {
        const fs = await import("fs");
        fs.appendFileSync(file(), JSON.stringify(entry) + "\n");
      } catch {}
    });
  },
});
