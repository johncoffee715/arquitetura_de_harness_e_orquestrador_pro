# Política de Segurança

## Conteúdo deste repositório

Este repositório é um **export sanitizado**. Ele **não deve conter** credenciais nem dados privados:
- `auth.json`, `.env`, `*.pem`, `*.key`
- `opencode.jsonc` real (apenas o exemplo com placeholders `${PROVIDER_API_KEY}`)
- `state/`, `logs/`, `node_modules/`, vault pessoal, pesos de modelos (`*.gguf`)

## Reportando uma vulnerabilidade

- **NÃO** abra issue pública com detalhes de vulnerabilidade ou conteúdo sensível.
- Use **GitHub Security Advisories** (aba *Security* → *Report a vulnerability*) para reporte
  privado, ou contate o mantenedor diretamente.

## Se você encontrar um segredo exposto

1. Não reproduza o valor em issues/PRs/forks.
2. Reporte via Security Advisory privado citando o caminho do arquivo e o tipo de segredo.
3. O mantenedor deve **revogar/rotacionar** a credencial imediatamente (revogação no provedor
   vale mais que qualquer limpeza de histórico).
