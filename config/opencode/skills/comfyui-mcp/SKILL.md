---
name: comfyui-mcp
description: "Ponte any-LLM ↔ ComfyUI local via MCP (instalar deps, gerar/iterar workflows, rodar, encerrar) — padrões de prompt."
version: 1.0.0
tags: [integracao-mcp, R75, R8, R80]
origin: "helenizado: yt 0dme9aIJhC4 + iuWmmOdc00Y (2026-09-25, lote C) — evidência em cerebro com IA/aprendizados/2026-09-25_yt-0dme9aIJhC4.md"
---

# comfyui-mcp — LLM ↔ ComfyUI local via MCP

## Tese
Para domínios com API/parâmetros estruturados, **MCP dedicado vence "LLM com shell amplo"** em
confiabilidade. O ComfyUI MCP expõe controle total da ComfyUI local (inclusive LLM de texto
código-aberto, ex.: Qwen local) como ferramenta: instala dependências nas pastas corretas, gera
workflow do zero, testa, itera por feedback textual e encerra a sessão.

## Quando usar / não usar
- **Usar**: operar ComfyUI sem o usuário clicar; workflow-gen do zero + iteração corretiva;
  migração de hardware assistida (instalar deps/otimizações para GPU nova, variantes de boot);
  pipelines encadeados (imagem → VLM local descreve → vídeo H3) disparadas por linguagem natural.
- **Não usar**: batch massivo determinístico (use `batch-comfyui`); leitura de arquivos locais
  (direto no fs é mais barato); quando a ComfyUI está fora do ar (fail-closed).

## Capacidades demonstradas (evidência E-xxx dos aprendizados)
- Instalação de modelos nas pastas certas sem intervenção (E-004).
- Workflow do zero por pedido ("upscale 4x + textura de pele realista" → 2ª passada de rosto)
  gerado, testado e refinado por texto (E-005, E-006).
- Pipeline composta: Krea 2 imagem → **Qwen3-VL-4B analisa o frame** → prompt temporal →
  MiniMax H3 local; flag low VRAM p/ 8GB (E-007, E-008).
- Encerrar/abrir a ComfyUI por comando ("fecha a ComfyUI") (E-009).
- Migração de hardware: "instale todas as dependências/otimizações p/ GPU X" → variantes de boot
  (fast/alto-VRAM/experimental) + launcher que detecta porta aberta (E-088) → **-33% tempo** de
  geração medido (E-078).

## Padrões de prompt (receita operacional)
1. **Instalar**: "instale as dependências do workflow W nas pastas corretas da ComfyUI".
2. **Gerar**: "crie workflow do zero para <objetivo>, teste, e itere até <critério>".
3. **Iterar**: feedback textual específico ("refine nitidez, 2ª passada de rosto").
4. **Pipeline**: "gere imagem em <modelo>, descreva com VLM, crie prompt de vídeo, rode H3".
5. **Encerrar**: "fecha a ComfyUI" — encerra o processo.

## Contramedidas (lições da evidência)
- **Pós-edição não solicitada**: LLM com poderes amplos pode editar a imagem "corretivamente"
  sem pedir (E-012). Regra: artefato puro fica em `ComfyUI/output/`; refutar qualquer edição
  fora do pedido.
- **Nomes de modelos via transcrição são ruidosos** — decompilar o repo real do MCP e validar
  o inventário de ferramentas antes de automatizar em cima.
- **Custo**: jobs de migração/otimização consomem cota do plano LLM rápido (7h de Codex Pro =
  semana de cota, E-073 cross-ref) — preferir LLM local aberto quando a tarefa permitir.

## Fronteiras (R2/R8 — não duplicar)
- `batch-comfyui` = batch por arquivos/asterisco; esta skill = ponte conversacional.
- `mcp-servers` (catálogo) = contrato de client-config genérico; esta skill = domínio ComfyUI.

## Checklist pré-uso
- [ ] ComfyUI local respondendo (ex.: `curl 127.0.0.1:8189/system_stats`)
- [ ] Repo real do ComfyUI MCP localizado e instalado (nome exato verificado, não o da transcrição)
- [ ] Inventário de tools do MCP listado antes de automatizar
- [ ] Gate: ratificar output/ puro (nenhuma pós-edição fora do pedido)
