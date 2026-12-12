---
name: indra-ocr
description: "OCR de documentos CPU puro (ONNX, 0 MB VRAM) — PDF/imagem → markdown/texto/JSON com bbox e ordem de leitura; 80+ idiomas; 15× Tesseract. Gatilhos: OCR, PDF para texto, imagem para markdown, digitalizar documento, extrair texto de scan, indra."
version: 1.0.0
date: 2026-10-21
origin: "lote D (ses_ea01f644) + ordem do dono 2026-10-21: agregar Indra ao bibliotecario/aprendiz/cientista"
category: "ingesta"
mode: "mecanica"
tags: "indra, ocr, pdf, cpu, onnx, rag, documento, aprendizado, invencao"
---

# indra-ocr — OCR de documentos em CPU (0 MB VRAM)

## CONCEITO
Indra OCR (datalab-to/indra) = 1.25M params, ONNX Runtime puro (sem PyTorch, sem GPU).
PDF/imagem → markdown/texto/JSON com caixas (bbox), ordem de leitura e labels de bloco
(Text, Section-Header, Table, Caption, Footnote...). 80+ idiomas. Bench: OmniParseBench
66.7 (71.4 com --math) vs Paddle PP-StructureV3 58.4 e Tesseract 19.3; 212 ms/página (4
cores), 44 p/s (32 cores). Limitações honestas: handwriting fraco (25.2%), tabelas
complexas, scans degradados (29.5%). Licença: código Apache 2.0; pesos OpenRAIL-M
(grátis p/ pessoal/pesquisa/startups <$20M — casa OK).

## GABARITO
- CLI: `indra-ocr arq.pdf` → md no stdout; `--format json` → linhas+blocos+conf;
  `--out DIR/` → um .md por input; `--cores N` limita (CASA: default 4 — vcore cut, nunca all-cores); `--mode ocr` força OCR;
  `--math` LaTeX (mais lento); `--keep-furniture` mantém cabeçalhos.
- Python: `indra_ocr.load(threads=4)` → `conv.convert(path)` → `page.markdown`,
  `page.blocks`, `page.lines`, `page.timings["total_ms"]`.
- Viewer local: `indra-ocr-viewer --port 8765` (comparação visual linha a linha).

## MECÂNICA (instalada e PROVADA nesta máquina)
- Venv dedicado: `{{WORKSPACE}}/tools/indra/venv/`
  - CLI: `tools/indra/venv/bin/indra-ocr` (SEMPRE `--cores 4` — vcore cut)
  - SDK: `tools/indra/venv/bin/python` + `import indra_ocr`
- Modelos (~76 MB) baixados de HF no 1º run, cache automático; `INDRA_OCR_MODEL_DIR`
  sobrescreve o cache.
- SMOKE 2026-10-21: PNG gerado com 2 linhas de texto → OCR reproduziu EXATAMENTE
  as duas linhas, 7.3s incluindo download+warmup, VRAM 0.

## GATES
- NUNCA em GPU: é CPU-only por design (não ocupa Vega; roda junto com ComfyUI).
- RAG no bibliotecário: markdown sai pronto p/ ingestão no vault (headings/tables).
- Scans degradados/complexos: declarar conf baixa, não fingir (R29) — se OCR duvidoso,
  marcar no output e seguir (CLI continua além de arquivos ilegíveis, exit 1 se algum falhou).
- Handwriting: expectativa BAIXA (25.2% bench) — usar como rascunho, nunca como verdade.
