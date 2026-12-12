# patch-transcrever.md — flag `--glossario` (FORJA #9, cruzamento-asr)

**APLICADO EM 2026-09-30** ao `harness/tooling/transcrever.py` (autorização
explícita do dono, modo autônomo; 2º disparo F6). sha256 antes
`798940f0…482e8` → depois `a147ef58…1169`; `patch -p1` limpo + `py_compile`
OK. Smoke: `--help` expõe a flag; self-test sintético (one() falso +
glossario.py REAL) ⇒ 3 substituições (comfy ui→ComfyUI, vi ram→VRAM,
lorá→LoRA), `.corrigido.txt`+`.diff` emitidos, batch rc=0; ASR real (2s,
venv parakeet) ⇒ transcrição escrita, batch rc=0. **Caveat medido**: o
subprocess usa `sys.executable` — sob o venv do parakeet (SEM pydantic) o
gate do mecanica.py quebra LOUD no stderr e a transcrição permanece como
está (fail-open por design, batch nunca morre); sob interpretador com
pydantic a correção dispara integral.

## O que a flag faz

Pós-processa CADA transcrição gerada com a skill cruzamento-asr
(`tooling/glossario.py corrigir <saida>`): corrige termos técnicos perdidos pelo
ASR (gap medido: comfyui=0/12, vram=0/12 no Parakeet) usando o glossário do
vault com edit-distance conservadora (só d≤1, alvo no glossário). Best-effort
fail-open: skill ausente ⇒ AVISO no stderr e a transcrição permanece como está
(o batch de transcrição NUNCA morre por causa do pós-processo). O .corrigido.txt
e o .diff nascem AO LADO do .txt; o .txt original permanece intacto.

## Como aplicar (quando aprovado)

    JÁ APLICADO (2026-09-30) — o bloco abaixo permanece como registro do
    diff aplicado byte-a-byte. Para reverter: `patch -R -p1 -d
    "{{WORKSPACE}}" -i /tmp/opencode/proposta.patch`
    (ou reconstrua o .patch do bloco abaixo).

## Verificação medida (2026-09-30, run real)

Pré-aplicação: diff validado em cópia /tmp — `APLICA_LIMPO+BYTE-IDENTICO+PY_COMPILE_OK`.
Pós-aplicação (arquivo real): dry-run OK, `patch -p1` exit 0, `py_compile` OK,
sha256 `a147ef580c81c53cb54d8f95e4f11c07c1f15d6aa9e7a946149e92af7cc41169`;
smokes sintético + ASR real no header acima.

## Diff

```diff
--- a/harness/tooling/transcrever.py
+++ b/harness/tooling/transcrever.py
@@ -96,6 +96,9 @@
 def main() -> int:
     ap = argparse.ArgumentParser(description="Transcricao local com Parakeet Redux (ONNX/CPU)")
     ap.add_argument("audio", nargs="*", help="arquivo(s) de audio/video; - para stdin")
+    ap.add_argument("--glossario", action="store_true",
+                    help="pos-processa a transcricao com skills/cruzamento-asr: corrige "
+                         "termos tecnicos perdidos pelo ASR (glossario do vault, d<=1)")
     ap.add_argument("-o", "--out-dir", default=".", help="diretorio de saida (padrao: .)")
     ap.add_argument("--timestamps", choices=("none", "segment", "word"), default="segment")
     ap.add_argument("--threads", type=int, default=8)
@@ -121,6 +124,16 @@
         if src.suffix.lower() not in AUDIO_SUFFIXES:
             print(f"AVISO: {src.name} extensao nao reconhecida, tentando assim mesmo", file=sys.stderr)
         r = one(src, out_dir, a.timestamps, a.threads)
+        if a.glossario:
+            glossario_py = (Path(__file__).resolve().parents[2]
+                            / "programas de apoio" / "opencode" / "config" / "opencode"
+                            / "skills" / "cruzamento-asr" / "tooling" / "glossario.py")
+            if glossario_py.is_file():
+                subprocess.run([sys.executable, str(glossario_py), "corrigir", str(r["out"])],
+                               check=False)
+            else:
+                print(f"AVISO: skill cruzamento-asr ausente ({glossario_py}); "
+                      "transcricao permanece como esta", file=sys.stderr)
         results.append(r)
         if not a.json:
             print(f"[{r['audio_s']:>8.1f}s audio]  {r['took_s']:>6.1f}s  "
```
