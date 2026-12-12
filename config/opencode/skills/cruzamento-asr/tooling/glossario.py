#!/usr/bin/env python3
"""glossario.py — GLOSSÁRIO-VAULT: pós-processador de transcrições ASR (FORJA #9).

GAP medido (newsletter proposta 9): Parakeet Redux é 14× tempo real MAS perde
termo técnico (comfyui=0, vram=0 vs Whisper 11/12) — 333+ vídeos ComfyUI na
fila. Decisão da semana: Whisper canônico, Parakeet índice temporal; o gap de
termos ficou SEM patch. Esta ferramenta é o patch: fecha o gap SEM trocar de
backend, corrigindo a saída de QUALQUER ASR com um glossário extraído do
próprio vault (aprendizados/ + wiki/ + skills/*/SKILL.md — nós ComfyUI,
modelos, flags).

CONSERVADORISMO (nunca corrige demais — 10 guardas; os 5 primeiros medidos no
primeiro run vermelho do fixture, que corrompeu 'travar'->tratar,
'canônicas'->canônica, 'log do'->logo, 'não dá'->nada e 'salva'->salvar):
  1. merge         — dois tokens adjacentes cuja concatenação normalizada
                     fica a distância <= 1 de um termo do glossário
                     ('comfy ui'->ComfyUI, 'vi ram'->VRAM, 'k sampler'->KSampler).
                     Bloqueado se: (a) AMBOS os tokens forem palavras comuns
                     curtas (<= 3 chars); (b) distância 1 com token de 1 letra
                     (protege 'o comfy', 'o checkpoint' de perder o artigo);
                     (c) o alvo for GENÉRICO (classe 'termo') e uma das metades
                     for stopword — 'log do'->logo e 'não dá'->nada nunca
                     acontecem; alvo técnico (VRAM/ComfyUI/GGUF) ainda pode
                     engolir stopword PT por acaso ('vi ram': 'vi' é PT de 'eu vi').
  2. normaliza     — token já é o termo, mas com acento/hífen errado
                     ('lorá'->lora, 'comfy-ui'->ComfyUI). Diferença só de caixa
                     NÃO é tocada ('comfyui' fica como está).
  3. proximidade   — token a distância EXATAMENTE 1 de um termo, ambos com
                     >= 4 chars, nem fonte nem alvo são palavras comuns E o
                     alvo tem grafia técnica (>= 1 maiúscula no canonical:
                     'quen'->Qwen passa; 'travar'->tratar e 'salva'->salvar
                     NUNCA — verbo PT a d=1 de termo genérico minúsculo é
                     armadilha, não erro de ASR). Blocklist PT/EN nunca
                     é fonte nem alvo.
  6. dígito (G1)   — token de origem OU canonical de alvo contendo DÍGITO =>
                     NUNCA substitui, em nenhuma operação. Medido: timestamp
                     '1106.60'->'R106.60' (dígito casado com ID de regra do
                     vault), '1011.68'->'E-011.68', '1007.60'->'100K.60',
                     'Em 10 minutos'->'E-010 minutos', 'de 20'->'D820',
                     'leva'->'L2VA'. Número é evidência (timestamp de
                     citação): intocável por princípio.
  7. caixa (G2)    — proximidade com alvo CAIXA-ALTA pura exige casamento
                     EXATO pós strip de acentos (d=0): 'grupo'≠GRPO,
                     'fácil'≠FAIL, 'importantes'≠IMPORTANTE, 'Rive'≠RIFE,
                     'DPSIC'≠PSIC morrem; 'lorá'->LoRA (d=0 pós acento+caixa)
                     e 'quen'->Qwen (alvo não-all-caps) SEGUEM vivos.
  8. blocklist (G3) — fontes PT/EN comuns MEDIDAS nos pares reais ('horas',
                     'facil', 'grupo', 'site', 'pull', 'acho', 'fale',
                     'esqueci', 'medo', 'fico', 'novo', 'ha', 'cost', 'mini',
                     'bacana', 'guia', 'melhor', 'leva'...) nunca são origem;
                     canonical que é palavra comum ('acao', 'fase', 'full',
                     'importante', 'rapido', 'esqueca', 'banana', 'guide',
                     'jamais', 'melhores'...) sai do índice — 'comfy ui'->ComfyUI
                     segue por merge de bigrama EXATO, não por single-token fuzzy.
  9. higiene (G4)  — chave cujo canonical vencedor é ASCII-fold minúsculo de
                     palavra PT com forma ACENTUADA concorrente no vault é
                     AMBÍGUA e nunca é alvo (abstenção): nunca desacentua PT
                     correto (medido: 'decisões'->'decisoes' ×6, 'princípio'->
                     'principio', 'relevância'->'relevancia', 'título'->'titulo')
                     e nunca impõe typo alheio ('limite'->'límite' espanhol).
                     Ambiguidade por frequência é indistinguível ('relevância'
                     6,5% ≈ 'límite' 6,2%): sem certeza, o corretor cala.
 10. métrica (G5)  — o relatório expõe 'regressoes_estimadas' (substituições
                     cuja FONTE é palavra PT/EN comum da blocklist) — a
                     transparência substitui o claim 'blocklist nunca é fonte',
                     falsificado em 2026-09-30 pelos pares reais do
                     granmestre-audit (Delta 2 de gm-Hhey8XwowEA; D5 de
                     gm-hFjJ_woQ9Q8: corretor NET-NEGATIVO, ~75% degradações).

V3 — LANGUAGE-GATE + FONTE-LIMPA + MÉTRICA BILINGUE (fix de produção
2026-09-30; evidência: gm-tV4VJpnXbPs Delta 1, gm-2HZOBs4sJlQ Delta 1,
gm-vvHkFbjJf8A D6): a guarda PT funcionou mas EN SANGRAVA — merges de
function words EN ('so we'->sobe, 'run it'->RunID, 'an AI'->ANSI, 'do
it'->dois, 'add it'->audit, 'so it'->SORT) e proximidade sobre comuns EN
('show'->Shot, 'Okay'->CKay, 'uses'->OSes) regrediam 15/16 subs num
transcript EN; e o glossário se AUTO-ENVENENAVA colhendo lixo de transcritos
corrompidos citados em notas ('MUCHO'/'ImageN'/'OSes' canonizados). Guardas:
  11. language-gate — detecta idioma dominante por frequência de marcadores
                     PT vs EN (threshold documentado em detectar_idioma:
                     >=16 hits e >=10x o outro; senão 'inseguro' => modo
                     PT-conservador). EN => ULTRA-CONSERVADOR: só casamento
                     EXATO casefold (normaliza + merge de concatenação d=0);
                     edit-distance JAMAIS (proximidade e merge d=1 mortos) e
                     alvo de grafia PT/ES JAMAIS (canonical acentuado sem
                     caixa técnica — 'camera'->'câmera' ×5 medido no EN real).
  12. fonte-limpa  — glossário NÃO se alimenta de ASR: rebuild EXCLUI
                     transcritos (partes 'pipeline'/'transcritos', nomes
                     *transcricao*/*transcrito*, *.corrigido.txt) e PURGA
                     canonicals lixo medidos (POISON_CANONICALS) do cache —
                     mata o loop auto-reforçante na origem.
  13. blocklist V3 — function words EN medidos nos 3 EN reais (it/we/an/be/
                     run/need/most/show/okay/window/typed/ones/uses/...) e
                     PT comuns que a caixa-alta de diffs canonizou como
                     'acronimo' (sobe/dois/novas/morto): nunca fonte nem
                     alvo; regressoes_estimadas passa a contar PT+EN.

V1.4 — LANGUAGE-GATE ES (fix de produção 2026-10-09, pendência aprovada pelo
dono; defeito W2.5 medido no lote 2026-10-06-mix-universal): o gate V1.2 só
conhecia EN/PT — áudio ES puro (8tN1XsoguD8/drQZAzMneyQ/ROBVfuPFi9M) caía no
modo PT e sangrava FPs de proximidade e merge: 'mismo'->Mimo ×23,
'simplemente'->'Simplesmente' ×17, 'mano'->Nano ×10, 'con un'->'CONN' ×6
(56 instâncias em 29 raws). Guardas:
  14. modo ES (L1)  — MARCADORES_ES discriminativos (mismo/simplemente/
                     entonces/pero/una/uno/sin/hace/hemos/los/del/...):
                     >= 8 hits E >= 0,5× max(pt,en) — razão MENOR que a do
                     EN/PT porque pt COLA no ES via palavras compartilhadas
                     ('que/ser/estar/todos': medido pt=170 vs es=142 em
                     8tN1XsoguD8) — => rota ULTRA-CONSERVADORA espelhando o
                     modo EN: SEM edit-distance com alvos PT, SEM merges de
                     caso; só casamento EXATO casefold (merge d=0 +
                     normaliza) e allowlist técnica (EN-like: sem alvos ES
                     no glossário da casa ainda — precisão sobre recall).
  15. blocklist ES  — os 4 pares medidos (mismo/mano/simplemente + 'con un'
                     = con+un) nunca são fonte nem alvo EM NENHUM modo:
                     'mano' é também gíria PT-BR legítima (7ddtxHbJ3u8/
                     J3eDeRyKAU8 são PT com mano->Nano medido) — a blocklist
                     mata a classe nos DOIS idiomas, o gate ES cuida do
                     resto. Guards dígito/caixa (G1/G2) preservados.

Toda substituição é logada com antes/depois (stderr + relatório JSON + .diff).

Uso (modo standalone — recebe .txt, devolve .corrigido.txt + diff):
    python3 glossario.py corrigir transcricao.txt
    python3 glossario.py corrigir transcricao.txt --json   # relatório estrito
Construção do glossário (cache JSON, rebuild determinístico byte-a-byte):
    python3 glossario.py build [--saida glossario.json]

Nota: harness/tooling/transcrever.py NÃO foi modificado — a integração
proposta (flag --glossario pós-transcrição) vive em tooling/patch-transcrever.md
como unified diff, para aprovação do orquestrador.
"""
from __future__ import annotations

import argparse
import difflib
import glob as globmod
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAIZ_SKILL = HERE.parent  # quarteto (SKILL.md/gabarito/mecanica/schema) vive na raiz
for _p in (str(RAIZ_SKILL), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

BASE = Path("{{WORKSPACE}}")
GLOBS_PADRAO = [
    str(BASE / "cerebro com IA" / "aprendizados" / "*.md"),
    str(BASE / "cerebro com IA" / "wiki" / "**" / "*.md"),
    str(BASE / "programas de apoio" / "opencode" / "config" / "opencode" / "skills" / "*" / "SKILL.md"),
]
GLOSSARIO_PADRAO = HERE / "glossario.json"
MIN_FREQ_TERMO = 20  # token genérico só vira termo com >= 20 ocorrências no vault
# V2 (2026-09-30): canonical acentuado (G4) + blocklist medida (G3) — caches V1
# carregam typos do vault como alvo ('decisoes') e são reconstruídos na hora.
# V3 (2026-09-30): language-gate (L1) + fonte-limpa/purge (L2) + blocklist
# bilingue (L3) — caches V2 carregam canonicals lixo de ASR ('MUCHO'/'ImageN'/
# 'OSes' medidos no gm-vvHkFbjJf8A D6) e são reconstruídos na hora.
# V4 (2026-09-30, FORJA R1): purge de 'CDance' (garble de Seedance canonizado
# — gm-vvHkFbjJf8A D7, mesma classe do 'confyui') + allowlist técnica (modo
# EN) + pass titles.tsv. Caches V3 com 'cdance' são reconstruídos na hora.
# V5 (2026-09-30, FORJA R1): purge de 'DPSIC'/'PSIC'/'deUA' (garbles de
# DeepSeek/lixo histórico canonizados por notas — medidos nos goldens PT e
# no lote batch4) + blocklist engordada ('cola'/'veta'/'pega'/'spark').
VERSAO_FORMATO = 5
# empate técnico: acrônimo (VRAM/GGUF) e nó ComfyUI (KSampler) vencem termo genérico
_RANK_CLASSE = {"acronimo": 0, "no": 1, "termo": 2, "flag": 9}

RE_TOKEN = re.compile(r"[A-Za-zÀ-ÿ0-9]+(?:-[A-Za-zÀ-ÿ0-9]+)*")
RE_FLAG = re.compile(r"(?<![\w-])--?[a-z][a-z0-9-]{2,}")

# Palavras comuns (normalizadas: minúsculas, sem acento) que NUNCA são termo do
# glossário nem fonte/alvo de correção. PT funcional + EN funcional + genéricas.
BLOCKLIST = frozenset("""
a as o os e de da do das dos num numa dum duma em no na nos nas por para pra
com sem sobre sob entre ate ja so tambem tao mas mais menos como quando onde
porque pois se caso entao agora aqui ali la depois antes durante desde apos
nao nada logo talvez ainda bem tao
que ta ai mim um uma ne to
contra perante pelo pela pelos pelas eu tu ele ela vos eles elas voce voces me
te lhe lhes meu minha meus minhas teu tua teus tuas seu sua seus suas nosso
nossa nossos nossas dela dele delas deles disso disto isso isto aquilo esse
essa este esta aquele aquela estes estas esses essas aqueles aquelas ser sou
era eram foi foram sera serao seria seriam estar estao estava estavam estive
esteve estarao ter tem tinha tinham tiveram tera terao vai vao vem veio
vieram vi viram viu ia iam vira vire virou virar virando dar da dou dei deram faz fazem fez fazia dizer diz
dizem disse dizia falar fala falam falou quer quero quis queria usar usa usam
usou usado usando ver vejo viu poder pode podem podia posso poderia saber
sabe sabia estar ficar fica ficam ficou chegar chega chegou entrar entra
sair sai saiu vir vem vieram quem qual quais coisa coisas dia dias tempo ano anos vez vezes
casa parte partes pessoa pessoas problema problemas erro erros solucao
solucoes exemplo exemplos resultado resultados trabalho trabalhos projeto
projetos sistema sistemas arquivo arquivos pasta pastas linha linhas campo
campos nome nomes valor valores dado dados memoria maquina maquinas video
videos audio audios imagem imagens texto textos codigo codigos rede redes
local locais geral total final inicial meio fim inicio comeco rosto corpo nenhum nenhuma algum alguma pouco pouca poucos poucas muito muita
muitos muitas todo toda todos todas outro outra outros outras mesmo mesma
ponto pontos base bases pose poses escolhe escolher semente sementes rodar
roda rodando legivel segundo segundos treinou estourou estoura amigo amigos
verdade mundo vida gente homem mulher crianca filho filhos porta cidade
pais estado estados porta quarto pela quando onde the and or for with
from this that these those then than there their them they some others only
also just like make made take took give given get got have has had will would
should could can may might must does did done said says say see seen saw work
works working time day days way ways thing things part parts about into onto
when where which while because without within between under over after before
during new old good bad big small first last next same different each every
all any what who how why not yes one two three four five six seven eight nine
ten video audio model file files folder line name value data server servers
engorda medida 2026-09-30 (falsificacao dos pares reais do granmestre-audit):
fontes PT/EN comuns que o corretor antigo degradava (Delta 2 gm-Hhey8XwowEA,
D5 gm-hFjJ_woQ9Q8) + alvos palavra-comum que saem do glossario/indice
horas facil grupo site pull request acho fale esqueci esqueco esquece esquecam
medo fico cedo leva ha cost mini bacana guia melhor importantes denovo novo
acao fase full importante rapido esqueca banana guide jamais melhores post
engorda V3 2026-09-30 (language-gate — EN sangra, 3 notas: gm-tV4VJpnXbPs
Delta 1, gm-2HZOBs4sJlQ Delta 1, gm-vvHkFbjJf8A D6): function words EN
medidos nos transcripts EN reais ('run it'->RunID, 'so we'->sobe, 'an
AI'->ANSI, 'do it'->dois, 'add it'->audit, 'now as'->novas, 'show'->Shot,
'Okay'->CKay, 'uses'->OSes, 'window'->Windows, 'typed'->Type-C) + PT comuns
que a caixa-alta de diffs do vault canonizou como 'acronimo' (sobe/dois/
novas/morto, freq 29-98). NUNCA fonte nem alvo; a métrica conta PT+EN.
it its we us an be been was were is are am run runs running need needs needed
most more much show shows okay ok now window windows face type types typed
ones uses images edit edits editing edited feel life probably probable club
add adds sobe dois novas morto
engorda V4 2026-09-30 (FORJA R1 — medição nos goldens PT com o glossário
inchado pelas notas do dia): 'cola o comando do NPM Install'->Colab (Hhey
L102 — verbo PT 'colar' rapaceado pela proximidade, classe G3 medida).
engorda V4b 2026-09-30 (medição no lote batch4 real, L9k1n1oQ_Eg PT):
'veta'/'pega' (verbos PT comuns rapaceados por Vega a d=1 — L18/L46) e
'spark' (Google Spark é OUTRO produto; 'Spark'->DSpark ×2 a d=1, L71/L93).
cola veta pega spark
engorda V1.4 2026-10-09 (language-gate-ES/W2.5, lote-2026-10-06-mix-universal,
aprovado-pelo-dono): stopwords-ES-que-viravam-FPs ('mismo'->'Mimo' x23,
'simplemente'->'Simplesmente' x17, 'mano'->'Nano' x10 — gíria-PT-BR-também,
'con'+'un'->'CONN' x6) — nunca-fonte-nem-alvo-em-qualquer-modo.
mismo mano simplemente con un
""".split())

# ---------------------------------------------------------------------------
# L1 — language-gate: marcadores discriminantes de idioma (chaves norm_key).
# Escolhidos por NÃO colidirem entre PT e EN (excluídos: e/o/a/no/so/to/do/me/
# da em? — 'to' PT-BR Coloquial 'tô', 'do' EN, 'so' PT 'só' vs EN 'so').
# ---------------------------------------------------------------------------
MARCADORES_PT = frozenset("""
que nao voce uma como isso esse essa este esta aquele aqui agora porque muito
muitos muitas ainda tambem entao sao foi vai tem gente cada sobre entre onde
quando depois antes tudo todos dia dias hoje coisa coisas vez vezes fazer
estar ser deles delas dele
""".split())
MARCADORES_EN = frozenset("""
the and you your we they it its was were been are is be am an of in on at to
for with this that these those have has had will would can could going know
think really very if not what when where which there here now get got make
take see say use about into after while other our out up down back over under
again than then them just like also most more much many show well want right
because does did done okay
""".split())
# V1.4 (2026-10-09): marcadores ES — discriminativos por NÃO colidirem em
# norm_key com PT nem EN (excluídos por colisão: que/como/esta/este/ser/ver/
# mas-via-'más'/vamos/porque/para/aqui/todo(s)/persona/'años'->anos/'grande'/
# 'forma'/'casa'/'nada' — todas existem em PT). Calibrado no lote real
# 2026-10-06-mix-universal: ES puro es=87-344 hits (3 arquivos) vs es<=1 nos
# 26 PT/EN — separação de 2 ordens de grandeza, mesmo piso de tokens.
MARCADORES_ES = frozenset("""
mismo simplemente entonces pero una uno muy tambien cuando donde sin hace
hemos estan mucho puede pueden ese esa estos esto las los del ahora asi
aunque tienen tiene eres nuestro nuestros
""".split())
# Threshold documentado (calibrado nos transcripts reais do granmestre-audit):
# EN puro: marcadores EN 30-49% dos tokens, PT ~0% | PT puro: PT 22-25%, EN <1%.
# Regra: idioma dominante = >= MIN_MARCADORES hits E >= RAZAO_DOMINANTE x o
# outro; abaixo disso (texto curto/misto) => 'inseguro' => modo PT-conservador.
MIN_MARCADORES = 16
RAZAO_DOMINANTE = 10
# Threshold ES (V1.4, calibrado no lote 2026-10-06-mix-universal): marcadores
# ES são discriminativos (es<=1 nos 26 PT/EN vs es=87-344 nos 3 ES), mas pt
# COLA no ES por palavras compartilhadas ('que'/'ser'/'estar'/'todos'/'antes'
# — medido pt=170 vs es=142 em 8tN1XsoguD8, pt=110 vs es=87 em ROBVfuPFi9M):
# a razão dominante do ES é 0,5× max(pt,en) — não 10× — e o piso é mínimo (8)
# para pegar também áudio ES curto. O modo ES é ultra-conservador: misfire
# só perde recall de d=1, nunca ganha FP (precisão sobre recall, doutrina V3).
MIN_MARCADORES_ES = 8
RAZAO_ES = 0.5

# ---------------------------------------------------------------------------
# L2 — fonte-limpa: canonicals lixo medidos (ASR-garbage canonizado por notas
# que citavam transcritos corrompidos — D6 gm-vvHkFbjJf8A). A chave INTEIRA sai
# do glossário no rebuild: o loop auto-reforçante (ASR erra -> nota ingere ->
# glossário canoniza -> corretor reescreve texto limpo) morre na origem.
# ---------------------------------------------------------------------------
POISON_CANONICALS = frozenset({
    "MUCHO",   # 'much'->MUCHO (ES-garbage; LKuflAKJVfE-transcricao-ES + notas)
    "ImageN",  # 'images'->ImageN (yt-Ilpwa9vqZ7s + wiki/summaries)
    "OSes",    # 'uses'/'ones'->OSes (gm-9kEQrWJU5Uc/gm-_BLcKahtIKA)
    "CKay",    # 'Okay'->CKay (gm-tV4VJpnXbPs Delta 1, gm-2HZOBs4sJlQ Delta 1)
    "confyui", # 'Confi UI'->confyui (gm-vvHkFbjJf8A — typo-garbage de ComfyUI)
    "CDance",  # 'C Dance'->CDance (gm-vvHkFbjJf8A D7 — garble de SEEDANCE
               # canonizado por notas que citavam o transcribo; o ground truth
               # do titles.tsv diz Seedance — o V1.2 'consertava' o garble
               # PARA DENTRO do garble, 12× por casamento d=0)
    "DPSIC",   # 'De PSIC'->DPSIC (gm-Hhey8XwowEA Delta 3 — garble de
               # DeepSeek canonizado por notas que citavam o transcribo;
               # medido 3× no golden PT com o cache V4)
    "PSIC",    # 'de PSIC'->PSIC (gm-Hhey8XwowEA Delta 3 — mesma classe de
               # garble de DeepSeek; acrônimo falso criado por citação de
               # nota em transcribo corrompido, freq 7 no cache V4)
    "deUA",    # 'deva'->deUA (lixo de ASR histórico — já documentado no
               # SKILL.md V1.1 ('deUA'/'CIVAI' canônizavam prosa) e medido
               # DE NOVO no lote batch4: L9k1n1oQ_Eg L27 'deva'->deUA)
})

# ---------------------------------------------------------------------------
# V1.3 — ALLOWLIST TÉCNICA (modo EN): alvos cujo garble d=1 é medido ou
# recall-loss documentado. O language-gate V1.2 matou o recall técnico EN
# inteiro (b4-4E1zzxORhWo D7: 'Liner'×3/'Guiner'×1/'Kleiner'×1 -> GLiNER
# preditos 0/5); esta lista REABRE edit-distance d=1 no modo EN SOMENTE para
# estes alvos (casefold-exato na chave normalizada). Entradas especulativas
# são VETADAS (R79): 'qwen' fora (colide com 'Owen' a d=1) e 'minimax' fora
# (colide com 'minima' — palavra real de conteúdo matemático).
# ---------------------------------------------------------------------------
ALLOWLIST_TECNICA = frozenset({
    "gliner",    # b4-4E1zzxORhWo D7: Liner×3 + Guiner×1 a d=1 (Kleiner d=2 fica)
    "comfyui",   # recall-loss V1.2 documentado: 'Comf UI'/'ConfUI' d=1 em EN
    "grok",      # 'Grock'×7 medido (Hhey8XwowEA) + recall-loss EN documentado
    "kaggle",    # 'keggle' d=1 — recall-loss V1.2 documentado ('gaggle' aceito)
    "gemini",    # 'Gemnai' medido D7 (d=2); nenhum comum a d=1
    "seedance",  # gm-vvHkFbjJf8A D7: alvo do pass titles.tsv; d=1 sem colisão
})


def norm_key(s: str) -> str:
    """minúsculas, sem acentos, sem separadores — chave canônica de glossário."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _grafia_tecnica(canonical: str) -> bool:
    """Grafia técnica: maiúscula INTERNA (ComfyUI/LoRA/KSampler/ChatGPT) ou
    toda-maiúscula (VRAM/GGUF/VAE/PRIME). Substantivo comum capitalizado
    (Nano/Banana/Ação/Fase/Edit/Willian — só a 1ª letra maiúscula) NÃO é
    termo técnico, é armadilha medida no run real de texto ASR."""
    return any(c.isupper() for c in canonical[1:]) or canonical.isupper()


def _tem_digito(s: str) -> bool:
    """G1 — número é evidência: token/canonical com dígito nunca é substituído.
    Medido no golden real: '1106.60'->'R106.60' (timestamp casado com ID de
    regra do vault), 'Em 10 minutos'->'E-010 minutos', 'leva'->'L2VA'."""
    return any(c.isdigit() for c in s)


def detectar_idioma(texto: str) -> tuple[str, dict]:
    """L1 — idioma dominante por frequência de marcadores PT vs EN.

    Heurística barata (sem modelo): conta tokens cuja chave norm_key está em
    MARCADORES_PT / MARCADORES_EN. Threshold documentado e calibrado nos
    transcripts reais do granmestre-audit: EN puro tem 30-49% de marcadores
    EN contra ~0% PT; PT puro tem 22-25% PT contra <1% EN — a fronteira
    '>=16 hits E >=10x o outro' separa com margem de 2 ordens de grandeza.
    Texto curto ou misto (nenhum lado domina) => 'inseguro' => o chamador
    cai no modo PT-conservador (regras atuais — default seguro da casa).
    Devolve (idioma, stats) com idioma em {'pt', 'en', 'inseguro'}.
    """
    chaves = [norm_key(t) for t in RE_TOKEN.findall(texto)]
    stats = {"tokens": len(chaves),
             "marcadores_pt": sum(1 for k in chaves if k in MARCADORES_PT),
             "marcadores_en": sum(1 for k in chaves if k in MARCADORES_EN)}
    pt, en = stats["marcadores_pt"], stats["marcadores_en"]
    if en >= MIN_MARCADORES and en >= RAZAO_DOMINANTE * max(pt, 1):
        return "en", stats
    if pt >= MIN_MARCADORES and pt >= RAZAO_DOMINANTE * max(en, 1):
        return "pt", stats
    return "inseguro", stats


def _modo_de_idioma(idioma: str) -> str:
    """inseguro => modo pt (PT-conservador: regras atuais). EN => modo en."""
    return "en" if idioma == "en" else "pt"


# ---------------------------------------------------------------------------
# V1.3 (2) — PASS titles.tsv: o pipeline grava id\ttítulo\tcanal ao lado dos
# transcritos; o título é ground truth de proper nouns declarado ANTES do
# ASR existir (gm-vvHkFbjJf8A D7: 'C Dance'->Seedance; 'ComfyUI + Wan 3.0
# BETTER than Seedance' no titles.tsv desde o download). Extração CONSERVADORA:
# só entra caixa INTERNA (ComfyUI) ou Capitalizada len>=4 (Seedance) — ALL-CAPS
# de título (BETTER/FREE/WORKFLOW) é grito, não nome; palavra CONHECIDA do
# glossário com canonical minúsculo ('router', 'unsloth', 'opencode') nunca é
# injetada: o título não contradiz a grafia canônica da casa.
# ---------------------------------------------------------------------------
def extrair_nomes_proprios(titulo: str, termos: dict) -> dict:
    nomes: dict[str, dict] = {}
    for m in RE_TOKEN.finditer(titulo):
        w = m.group(0)
        k = norm_key(w)
        if len(k) < 4 or k in BLOCKLIST or _tem_digito(w) or w.isupper():
            continue  # curto / comum / com dígito / ALL-CAPS de título
        if not (any(c.isupper() for c in w[1:]) or w[0].isupper()):
            continue
        existente = termos.get(k)
        if existente and existente["canonical"] == existente["canonical"].lower():
            continue  # palavra CONHECIDA de canonical minúsculo: não injeta
        nomes[k] = {"canonical": existente["canonical"] if existente else w,
                   "classe": "no", "freq": existente["freq"] if existente else 0}
    return nomes


def _nomes_do_titles(ent: Path, termos: dict) -> tuple[dict, Path | None]:
    """Procura titles.tsv ao lado do transcrito (e 1 nível acima) e devolve
    os proper nouns da linha DO PRÓPRIO vídeo — a ligação arquivo↔título é
    explícita: nunca injeta nomes de outros vídeos do lote."""
    vid = ent.stem
    for pasta in (ent.parent, ent.parent.parent):
        tsv = pasta / "titles.tsv"
        if not tsv.is_file():
            continue
        try:
            with open(tsv, encoding="utf-8", errors="replace") as f:
                for linha in f:
                    partes = linha.rstrip("\n").split("\t")
                    if len(partes) >= 2 and partes[0].strip() == vid:
                        return extrair_nomes_proprios(partes[1], termos), tsv
        except OSError:
            pass
        return {}, None  # titles.tsv do lote existe mas não cobre este vídeo
    return {}, None


def _alvo_grafia_pt_es(canonical: str) -> bool:
    """L1 — alvo com grafia PT/ES (acentuado, sem caixa técnica) nunca em
    texto EN. Medido no transcript EN real gm-vvHkFbjJf8A: 'camera'->'câmera'
    ×5 (normaliza d=0 — a PT-ização exata que os guardas G1-G5 não viam).
    Alvos técnicos acentuados não existem no glossário da casa; grafia com
    caixa técnica (LoRA/ComfyUI) segue válida em qualquer idioma."""
    return bool(_RE_ACENTO.search(canonical)) and not _grafia_tecnica(canonical)


_RE_ACENTO = re.compile(r"[áàâãéêíïóôõöúüçñ]", re.IGNORECASE)


def _canonical_higienico(counter: Counter) -> str | None:
    """G4 — higiene do canonical: ASCII-fold de palavra PT minúscula nunca é
    grafia-alvo quando existe forma ACENTUADA concorrente na mesma chave.
    Medido no vault: 'decisões'×127 vs 'decisoes'×67 (path citado), 'limite'×70
    vs 'límite'×5 (typo espanhol), 'título'×44 vs 'titulo'×155, 'contínua'×11
    vs 'continua'×64 — duas grafias brigando = AMBIGUIDADE, e ambiguidade por
    frequência é indistinguível ('relevância' 6,5% ≈ 'límite' 6,2%): o corretor
    se ABSTÉM (chave não vira alvo; nunca desacentua PT correto como
    'decisões'->'decisoes' ×6 medido, nunca impõe typo alheio como
    'limite'->'límite'). Grafia com caixa técnica (LoRA/ComfyUI/VRAM) ou
    acentuada majoritária ('memória'×208) segue decidida por frequência."""
    formas = sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
    canonical = formas[0][0]
    if canonical != canonical.lower() or _RE_ACENTO.search(canonical):
        return canonical  # caixa técnica ou acentuada: frequência decide
    if any(_RE_ACENTO.search(s) for s in counter):
        return None  # fold minúsculo com concorrente acentuada: ABSTÉM
    return canonical


def dist_le1(a: str, b: str) -> int:
    """Distância de Levenshtein capped em 2 (retorna 0, 1 ou 2)."""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return 2
    if la == lb:
        d = sum(1 for x, y in zip(a, b) if x != y)
        return d if d <= 1 else 2
    if la > lb:
        a, b = b, a  # agora b é o maior por 1 caractere
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return 1 if a[i:] == b[i + 1:] else 2


def dist_le2(a: str, b: str) -> int:
    """Levenshtein real capped em 3 (retorna 0, 1, 2 ou 3) — usado SÓ pelo
    detector 'quase_termo' (d<=1 na prática, via _busca_proxima). Mantido
    como utilitário cap-3: o pass titles.tsv usa dist_cap(..., 3)."""
    return dist_cap(a, b, 3)


def dist_cap(a: str, b: str, lim: int) -> int:
    """Levenshtein com early-exit em lim+1 (strings curtas: custo ok).

    O pass titles.tsv (op 'titulo') usa lim=3: 'C Dance'->Seedance é d=3
    ('cdance'->'seedance' — o ASR OUVIU 'See dance' e escreveu 'C Dance';
    inalcançável pelo d<=1 clássico). Só proper nouns do título do PRÓPRIO
    vídeo, com os gates de caixa/unidade/dígito, ganham esse orçamento."""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if abs(la - lb) > lim:
        return lim + 1
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        ca = a[i - 1]
        for j in range(1, lb + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1,
                         prev[j - 1] + (ca != b[j - 1]))
        if min(cur) > lim:
            return lim + 1
        prev = cur
    return prev[lb] if prev[lb] <= lim else lim + 1


def sha256_arquivo(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 16), b""):
            h.update(bloco)
    return h.hexdigest()


def coletar_fontes(globs: list[str]) -> list[Path]:
    """Fontes do glossário. Transcrições ASR são EXCLUÍDAS (L2 fonte-limpa):
    são a ENTRADA da ferramenta, não referência — medido no run real: lixo de
    ASR canônizado ('deUA', 'CIVAI', 'Mimo', 'AIME') corrigia prosa PARA
    DENTRO do lixo; e no V3 (gm-vvHkFbjJf8A D6) o envenenamento voltou pela
    porta dos arquivos: qualquer glob que alcance pipeline/transcritos ou
    *.corrigido.txt não colhe NADA daí — o glossário só se alimenta de
    aprendizados/wiki/skills humano-curados."""
    vistos: set[Path] = set()
    for g in globs:
        for s in globmod.glob(g, recursive=True):
            p = Path(s)
            if not p.is_file():
                continue
            nome = p.name.lower()
            partes = {x.lower() for x in p.parts}
            if ("transcricao" in nome or "transcrito" in nome
                    or "transcritos" in partes or "pipeline" in partes
                    or nome.endswith(".corrigido.txt") or nome.endswith(".diff")):
                continue
            vistos.add(p)
    return sorted(vistos)


def construir_glossario(fontes: list[Path]) -> dict:
    """Extrai termos do vault. Determinístico: fontes ordenadas + sort_keys."""
    por_chave: dict[str, Counter] = {}
    flags: Counter = Counter()
    for p in fontes:
        try:
            texto = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in RE_FLAG.finditer(texto):
            flags[m.group(0)] += 1
        for m in RE_TOKEN.finditer(texto):
            w = m.group(0)
            k = norm_key(w)
            if len(k) < 3 or k in BLOCKLIST:
                continue
            por_chave.setdefault(k, Counter())[w] += 1

    termos: dict[str, dict] = {}
    for k in sorted(por_chave):
        counter = por_chave[k]
        total = sum(counter.values())
        caps = sum(c for s, c in counter.items() if s.isupper() and 2 <= len(s) <= 8)
        misto = sum(c for s, c in counter.items()
                    if len(s) >= 4 and sum(ch.isupper() for ch in s) >= 2)
        if caps >= 2:
            classe = "acronimo"
        elif misto >= 2:
            classe = "no"
        elif total >= MIN_FREQ_TERMO and len(k) >= 4:
            classe = "termo"
        else:
            continue
        canonical = _canonical_higienico(counter)
        if canonical is None:
            continue  # G4: fold×acento ambíguos — a chave nunca é alvo
        if canonical in POISON_CANONICALS:
            continue  # L2: lixo de ASR canonizado — purge na ORIGEM (cache limpo)
        termos[k] = {"canonical": canonical, "freq": total, "classe": classe}

    return {
        "_meta": {"versao": VERSAO_FORMATO, "min_freq": MIN_FREQ_TERMO,
                  "total_fontes": len(fontes),
                  "fontes": {str(p): sha256_arquivo(p) for p in fontes}},
        "termos": termos,
        "flags": {f: n for f, n in sorted(flags.items())},
    }


def glossario_atual(caminho: Path, globs: list[str], forcar: bool = False) -> tuple[dict, bool]:
    """Cache com rebuild determinístico: reconstrói só se fontes mudarem (sha256)."""
    caminho = Path(caminho)
    fontes = coletar_fontes(globs)
    if not fontes:
        raise SystemExit(f"nenhuma fonte encontrada para os globs: {globs}")
    manifesto = {str(p): sha256_arquivo(p) for p in fontes}
    if not forcar and caminho.exists():
        try:
            cache = json.loads(caminho.read_text(encoding="utf-8"))
            # versão < V2 carrega canonical ASCII-fold venenoso (G4): rebuild
            if (cache.get("_meta", {}).get("versao") == VERSAO_FORMATO
                    and cache.get("_meta", {}).get("fontes") == manifesto):
                return cache, False
        except (json.JSONDecodeError, OSError):
            pass
    g = construir_glossario(fontes)
    if not g["_meta"]["fontes"] == manifesto:  # fontes mudaram durante o scan
        g["_meta"]["fontes"] = manifesto
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(g, ensure_ascii=False, sort_keys=True, indent=1),
                       encoding="utf-8")
    return g, True


def _montar_indice(termos: dict) -> tuple[dict, dict]:
    """exato: chave->canonical (len>=3) | por_len: tamanho->chaves (len>=4).

    Higiene do índice (G1/G3, cache-independente): canonical que é palavra
    comum da blocklist ('acao'/'fase'/'Full'/'IMPORTANTE' — armadilhas medidas
    nos pares reais), canonical com DÍGITO ('R106'/'E-011'/'L2VA' — timestamps
    e quantidades) ou canonical dessincronizado da chave NUNCA é alvo."""
    exato: dict[str, str] = {}
    por_len: dict[int, dict[str, tuple[str, int, int]]] = {}
    for k, info in termos.items():
        if info.get("classe") == "flag":
            continue  # flags são conteúdo do glossário, nunca alvo de correção
        canonical = info["canonical"]
        kc = norm_key(canonical)
        if kc != k or kc in BLOCKLIST or _tem_digito(canonical):
            continue
        rank = _RANK_CLASSE.get(info.get("classe"), 2)
        exato[k] = canonical
        if len(k) >= 4:
            por_len.setdefault(len(k), {})[k] = (
                canonical, rank, info.get("freq", 0))
    return exato, por_len


def _busca_proxima(s: str, por_len: dict) -> tuple[int, int, str, str] | None:
    """Melhor candidata a distância <= 1 (chaves >= 4 chars).

    Empate por distância prefere classe técnica (acrônimo/nó ComfyUI) a termo
    genérico — evita que um verbo PT casual ('vira') rapace um merge técnico
    ('vi ram' -> VRAM). V1.3 (FORJA R1, medido no batch4): em empate de
    distância E rank, canonical com GRAFIA TÉCNICA vence canonical minúsculo —
    'Liner' (garble de GLiNER, D7 b4-4E1zzxORhWo) perdia para 'linear'
    ('acronimo' falso: ênfase ALL-CAPS 'LINEAR em tokens' de nota) e a
    allowlist nunca via o alvo certo. Empate final: ordem alfabética.
    Devolve (distancia, rank, chave, canonical, freq)."""
    melhor: tuple[int, int, int, str, str, int] | None = None
    for tamanho in (len(s) - 1, len(s), len(s) + 1):
        for chave, (canonical, rank, freq) in por_len.get(tamanho, {}).items():
            d = dist_le1(s, chave)
            if d > 1:
                continue
            minusculo = 1 if canonical == canonical.lower() else 0
            chave_tup = (d, minusculo, rank, chave)
            if melhor is None or chave_tup < (melhor[0], melhor[1],
                                              melhor[2], melhor[3]):
                melhor = (d, minusculo, rank, chave, canonical, freq)
    return melhor


# ---------------------------------------------------------------------------
# V1.3 (FORJA R1) — FUNÇÃO WORD PT na 1ª metade de merge é leitura plausível
# demais ('sem rush da vida' != SemRush — medido no golden PT hFjJ_woQ9Q8 L67
# com o cache V4 inchado pelas notas do dia). É a doutrina V1.2 do alvo
# genérico ('log do'->logo, 'não dá'->nada) ESTENDIDA para alvos técnicos:
# preposição/artigo PT colado em produto CamelCase quase sempre é prosa.
# 'vi ram'->VRAM segue vivo ('vi' é verbo, não function word).
# ---------------------------------------------------------------------------
PT_FUNCTION_MERGE = frozenset({
    "de", "da", "do", "das", "dos", "sem", "com", "por", "para", "pra",
    "em", "no", "na", "nos", "nas", "um", "uma", "que",
})


def _troca_merge(s1: str, s2: str, por_len: dict,
                 exata_only: bool = False) -> tuple[str, int] | None:
    k1, k2 = norm_key(s1), norm_key(s2)
    if not k1 or not k2:
        return None
    if _tem_digito(s1) or _tem_digito(s2):
        return None  # G1: 'Em 10'->'E-010' e 'de 20'->'D820' medidos no golden
    # V1.3: 'sem rush'->SemRush medido — function word PT na 1ª metade nunca
    # alimenta merge (qualquer d, qualquer classe de alvo).
    if k1 in PT_FUNCTION_MERGE:
        return None
    # V1.3 (FORJA R1, medido no batch4 L9k L4): metade de 1 LETRA que é
    # article/conjunção PT blocklistada ('e','a','o') morre em QUALQUER d —
    # 'Agent e'->agente engolia a conjunção ('não é o Agent e a...'). Letra
    # técnica de 1 char SEGUE viva: 'k sampler'->KSampler é keeper medido
    # do fixture B ('K' é a letra que o ASR separou, como 'C Dance').
    if (len(k1) == 1 and k1 in BLOCKLIST) or (len(k2) == 1 and k2 in BLOCKLIST):
        return None
    # dois tokens comuns com um deles curtinho: quase sempre prosa ('no de', 'e ou')
    if k1 in BLOCKLIST and k2 in BLOCKLIST and (len(k1) <= 3 or len(k2) <= 3):
        return None
    cand = _busca_proxima(k1 + k2, por_len)
    if cand is None:
        return None
    d, rank, chave, canonical = cand[0], cand[2], cand[3], cand[4]
    # L1 (modo EN): merge só de concatenação EXATA casefold — edit-distance
    # JAMAIS. Mata a classe inteira medida nos EN reais ('run it'->RunID,
    # 'so we'->sobe, 'do it'->dois, 'add it'->audit, 'so it'->SORT, todos d=1);
    # 'comfy ui'->ComfyUI e 'web mcp'->WebMCP (d=0) seguem vivos em EN.
    # V1.3 — allowlist técnica: d=1 volta a valer no modo EN SOMENTE quando o
    # ALVO é allowlistado (casefold-exato da chave) — 'Comf UI'->ComfyUI
    # (recall-loss documentado) revive; 'run it'->RunID segue morto (alvo fora
    # da lista + guardas de blocklist abaixo).
    if exata_only and d != 0 and chave not in ALLOWLIST_TECNICA:
        return None
    # distância 1 com token de 1 letra engoliria artigo/preposição ('o comfy', 'a canny')
    if d == 1 and (len(k1) == 1 or len(k2) == 1):
        return None
    # V1.3 higiene (FORJA R1): a classe técnica se mede no CANONICAL, não na
    # contagem de superfícies — alvo de canonical MINÚSCULO ('router', novo
    # no cache V4 por notas do dia) não engole metade blocklistada em d>=1.
    # Medido no golden PT: 'vou ter'->router ('para eu ter offline', Hhey
    # L206). 'vi ram'->VRAM segue vivo (canonical MAIÚSCULO, d=1, keeper).
    if d >= 1 and canonical == canonical.lower() and (k1 in BLOCKLIST or k2 in BLOCKLIST):
        return None
    if rank >= _RANK_CLASSE["termo"]:
        # alvo GENÉRICO (minúsculo, só freq): exige concatenação EXATA e nenhuma
        # metade stopword — 'check point'->checkpoint passa; 'que era'->quebra,
        # 'não tá'->nota, 'supor tá'->suporte e 'log do'->logo nunca acontecem.
        if d != 0 or k1 in BLOCKLIST or k2 in BLOCKLIST:
            return None
    elif d == 1 and len(k1) + len(k2) == len(chave):
        # alvo técnico com substituição de 1 DÍGITO = outro produto, não o termo
        # (medido no run real: 'RTX 5060'->RTX5090)
        difs = [(x, y) for x, y in zip(k1 + k2, chave) if x != y]
        if len(difs) == 1 and difs[0][0].isdigit() and difs[0][1].isdigit():
            return None
    return canonical, d


def _troca_exata(s: str, exato: dict) -> str | None:
    if _tem_digito(s):
        return None  # G1: token numérico (timestamp/quantidade) é intocável
    k = norm_key(s)
    if len(k) < 3 or k in BLOCKLIST:
        return None
    canonical = exato.get(k)
    if canonical is None or s.lower() == canonical.lower():
        return None  # diferença só de caixa: não mexe
    return canonical


def _troca_proxima(s: str, exato: dict, por_len: dict,
                   so_allowlist: bool = False) -> tuple[str, int] | None:
    if _tem_digito(s):
        return None  # G1: '1106'->'R106', '1007'->'100K', '1251'->'125B' medidos
    k = norm_key(s)
    if len(k) < 4 or k in BLOCKLIST or k in exato:
        return None
    cand = _busca_proxima(k, por_len)
    if cand is None or cand[0] != 1:
        return None  # d==0 impossível aqui; >1 é recusa
    canonical = cand[4]
    # V1.3 — allowlist técnica: no modo EN a proximidade só existe para os
    # alvos medidos ('Liner'->GLiNER, 'Grock'->Grok, 'keggle'->Kaggle);
    # TODOS os guardas abaixo seguem valendo (fonte comum, grafia técnica,
    # G1 dígito, G2 caixa-alta). Alvo fora da lista => modo EN calado.
    if so_allowlist and norm_key(canonical) not in ALLOWLIST_TECNICA:
        return None
    # proximidade é a operação mais arriscada: alvo tem que ter grafia TÉCNICA
    # (>= 1 maiúscula no canonical). Mata 'travar'->tratar, 'salva'->salvar,
    # 'canônicas'->canônica — verbo PT a d=1 de termo genérico minúsculo é
    # armadilha medida no primeiro run vermelho — e mantém 'quen'->Qwen.
    if canonical == canonical.lower():
        return None
    # G2 — caixa/acento: alvo CAIXA-ALTA pura a distância 1 é armadilha medida
    # ('grupo'->GRPO, 'fácil'->FAIL, 'importantes'->IMPORTANTE, 'Rive'->RIFE,
    # 'DPSIC'->PSIC); casamento EXATO pós strip de acentos (d=0, via exata)
    # segue vivo — 'lorá'->LoRA e 'quen'->Qwen (alvo não-all-caps) preservados.
    if canonical.isupper() and any(c.isalpha() for c in canonical):
        return None
    return canonical, 1


def _troca_titulo(s1: str, s2: str | None,
                  nomes: dict) -> tuple[str, int] | None:
    """V1.3 (2) — op 'titulo': casamento de PROPER NOUN injetado do
    titles.tsv DO PRÓPRIO vídeo, a distância <= 3. O título é ground truth
    declarado pelo pipeline antes de o ASR existir (gm-vvHkFbjJf8A D7), por
    isso E SOMENTE essas chaves ganham d<=3: 'C Dance'->Seedance é d=3
    ('cdance'->'seedance' — o ASR OUVIU 'See dance'; inalcançável pelo
    edit-distance d<=1 clássico). Guardas:
      * dígito na fonte JAMAIS (G1 — '13.0' é intocável, medido);
      * metade na blocklist JAMAIS ('see dance' morto: 'see' é comum EN);
      * token ÚNICO exige CAIXA INTERNA ('CDance') — Capitalizado puro
        ('Cut','Test') NUNCA dispara sozinho: mata 'Cut'->'Cuts' de título;
      * bigrama exige 2ª metade Capitalizada ('C Dance', 'Confi UI') OU
        1ª metade letra única MAIÚSCULA ('C dance' — o ASR divide o nome);
      * casamento ÚNICO: 2 nouns do título a d<=3 => ABSTÉM.
    Devolve (canonical, distancia) ou None."""
    if _tem_digito(s1) or (s2 is not None and _tem_digito(s2)):
        return None
    if s2 is None:
        k = norm_key(s1)
        if len(k) < 5 or k in BLOCKLIST or k in nomes:
            return None
        if not any(c.isupper() for c in s1[1:]):
            return None  # Capitalizado puro não dispara (só caixa INTERNA)
    else:
        k1, k2 = norm_key(s1), norm_key(s2)
        if not k1 or not k2 or k1 in BLOCKLIST or k2 in BLOCKLIST:
            return None
        if not ((len(k1) == 1 and len(s1) == 1 and s1.isupper())
                or (s2[0].isupper() and len(s2) > 1)):
            return None
        k = k1 + k2
        if len(k) < 6:
            return None
    melhor: tuple[int, str] | None = None
    empate = False
    for chave, info in sorted(nomes.items()):
        d = dist_cap(k, chave, 3)
        if d == 0 or d > 3:
            continue  # d=0 é case-only (normaliza cuida); >3 é recusa
        if melhor is None or d < melhor[0]:
            melhor, empate = (d, info["canonical"]), False
        elif d == melhor[0]:
            empate = True
    if melhor is None or empate:
        return None
    return melhor[1], melhor[0]


def _busca_proxima2(s: str, por_len: dict) -> str:
    """V1.3 (3) — sugestão d<=1 com canonical de GRAFIA TÉCNICA (o mesmo
    critério de alvo da proximidade): alimenta o motivo 'quase_termo' da
    saída tipada. Calibrado no golden real: d<=2 sugeria 'assim'->ANSI,
    'abre'->ABAC, 'acha'->ADHD (qualquer palavra de 4-6 chars está a d<=2
    de ALGUM acrônimo do vault) — o orçamento de SUGESTÃO é d<=1, igual ao
    de correção. 'brand'->branch não é sugerido: 'branch' é canonical
    minúsculo — sugestão técnica só, contra o ruído medido."""
    cand = _busca_proxima(s, por_len)
    if cand is None or cand[0] != 1:
        return ""
    canonical = cand[4]
    return canonical if canonical != canonical.lower() else ""


# Lista de revisão, não censo: no golden PT medido, o motivo 'repetido'
# sozinho varre ~100 palavras comuns de prosa fora da blocklist ('estou',
# 'nesse', 'mostrar'). O CAP ordena por prioridade de motivo e contagem —
# garbles centrais (capitalizados ou muito repetidos) ficam no topo.
MAX_NAO_RESOLVIDOS = 40
_PRIOR_MOTIVO = {"quase_termo": 0, "maiusculo_desconhecido": 1,
                 "repetido_desconhecido": 2}


def _detectar_nao_resolvidos(texto: str, termos: dict) -> list[dict]:
    """V1.3 (3) — termo_nao_resolvido[]: o corretor V1.2 SILANCIava sobre
    garble não-casado, e o downstream citava o garble como fato (gm-
    Hhey8XwowEA Delta 3: 'RIFE Colders' virou citação; ~4% das linhas com
    segmento garbled não-flagado). Sinais determinísticos por chave normalizada
    (desconhecida = fora do glossário E da blocklist, sem dígito, len>=4):
      * quase_termo            — d<=1 de canonical TÉCNICO (o corretor viu o
                                 alvo e se absteve por guarda: revisar);
      * maiusculo_desconhecido — caixa alta fora do início do segmento
                                 ('Selício', 'PSIC': o ASR capitaliza o que
                                 acha proper noun);
      * repetido_desconhecido  — >=2 ocorrências consistentes (garble de
                                 termo central: 'colder'×6, 'brand'×17).
    Falso-positivo documentado (medição no golden PT): 'olha'/'brasil'
    aparecem por serem desconhecidas do vault — a lista é SUSPEITA p/ revisão
    (consumidor trata como claim_sem_evidencia), não veredito."""
    exato, por_len = _montar_indice(termos)
    cand: dict[str, dict] = {}
    for num, linha in enumerate(texto.split("\n"), 1):
        toks = list(RE_TOKEN.finditer(linha))
        primeiro = next((i for i, m in enumerate(toks)
                         if not m.group(0)[:1].isdigit()), 0)
        for idx, m in enumerate(toks):
            w = m.group(0)
            k = norm_key(w)
            if len(k) < 4 or k in BLOCKLIST or k in exato or _tem_digito(w):
                continue
            c = cand.setdefault(k, {"formas": Counter(), "linha": num,
                                    "quase": "", "upper_meio": False})
            c["formas"][w] += 1
            if any(ch.isupper() for ch in w) and idx > primeiro:
                c["upper_meio"] = True
            if not c["quase"]:
                c["quase"] = _busca_proxima2(k, por_len) or ""
    saida: list[dict] = []
    for k in sorted(cand):
        c = cand[k]
        total = sum(c["formas"].values())
        if c["quase"]:
            motivo = "quase_termo"
        elif c["upper_meio"]:
            motivo = "maiusculo_desconhecido"
        elif total >= 2:
            motivo = "repetido_desconhecido"
        else:
            continue
        saida.append({"linha": c["linha"],
                      "segmento": c["formas"].most_common(1)[0][0],
                      "motivo": motivo, "ocorrencias": total,
                      "alvo_sugerido": c["quase"]})
    saida.sort(key=lambda t: (_PRIOR_MOTIVO[t["motivo"]], -t["ocorrencias"],
                             t["segmento"].lower()))
    return saida[:MAX_NAO_RESOLVIDOS]


def corrigir_texto(texto: str, termos: dict, modo: str | None = None,
                   nomes_titulo: dict | None = None
                   ) -> tuple[str, list[dict], int, int]:
    """Aplica merge/normaliza/proximidade/titulo linha a linha, preservando o
    resto byte a byte. `modo` ('pt'|'en'|None): None => auto-detecção (L1).
    No modo 'en' a correção é ULTRA-CONSERVADORA com duas aberturas V1.3:
    casamento EXATO casefold (merge d=0 + normaliza) e a ALLOWLIST técnica
    (proximidade/merge d=1 SÓ para alvos allowlistados — 'Liner'->GLiNER);
    edit-distance para qualquer outro alvo segue MORTO, alvo PT/ES nunca.
    `nomes_titulo` (pass titles.tsv) habilita a op 'titulo' (d<=2, só para
    os proper nouns do título DO PRÓPRIO vídeo). 'pt' => regras clássicas."""
    if modo is None:
        modo = _modo_de_idioma(detectar_idioma(texto)[0])
    ultra = modo == "en"
    nomes_titulo = nomes_titulo or {}
    exato, por_len = _montar_indice(termos)
    subs: list[dict] = []
    linhas_out: list[str] = []
    tokens_lidos = 0
    for num, linha in enumerate(texto.split("\n"), 1):
        toks = list(RE_TOKEN.finditer(linha))
        tokens_lidos += len(toks)
        decisoes: list[tuple[int, int, str | None]] = []  # (índice, consumo, novo|None)
        i = 0
        while i < len(toks):
            s = toks[i].group(0)
            troca = None
            if i + 1 < len(toks) and linha[toks[i].end():toks[i + 1].start()] == " ":
                troca = _troca_merge(s, toks[i + 1].group(0), por_len,
                                    exata_only=ultra)
                if troca and ultra and _alvo_grafia_pt_es(troca[0]):
                    troca = None  # L1: alvo PT/ES em texto EN ('câmera')
                if troca:
                    decisoes.append((i, 2, troca[0]))
                    subs.append({"linha": num, "antes": f"{s} {toks[i + 1].group(0)}",
                                 "depois": troca[0], "op": "merge", "distancia": troca[1]})
                    i += 2
                    continue
            troca_s = _troca_exata(s, exato)
            if ultra and troca_s and _alvo_grafia_pt_es(troca_s):
                troca_s = None  # L1: alvo PT/ES em texto EN ('câmera')
            if troca_s:
                decisoes.append((i, 1, troca_s))
                subs.append({"linha": num, "antes": s, "depois": troca_s,
                             "op": "normaliza", "distancia": 0})
                i += 1
                continue
            # V1.3: proximidade vive nos DOIS modos — no modo EN só para
            # alvos da allowlist técnica (casefold-exata); PT inalterado.
            prox = _troca_proxima(s, exato, por_len, so_allowlist=ultra)
            if prox:
                decisoes.append((i, 1, prox[0]))
                subs.append({"linha": num, "antes": s, "depois": prox[0],
                             "op": "proximidade", "distancia": 1})
                i += 1
                continue
            if nomes_titulo:
                # V1.3 (2): op 'titulo' — proper nouns do titles.tsv d<=2.
                # Bigrama primeiro ('C Dance', 'Confi UI'); depois token
                # único de caixa interna ('CDance').
                tit = None
                if (i + 1 < len(toks)
                        and linha[toks[i].end():toks[i + 1].start()] == " "):
                    tit = _troca_titulo(s, toks[i + 1].group(0), nomes_titulo)
                    if tit:
                        decisoes.append((i, 2, tit[0]))
                        subs.append({"linha": num,
                                     "antes": f"{s} {toks[i + 1].group(0)}",
                                     "depois": tit[0], "op": "titulo",
                                     "distancia": tit[1]})
                        i += 2
                        continue
                tit = _troca_titulo(s, None, nomes_titulo)
                if tit:
                    decisoes.append((i, 1, tit[0]))
                    subs.append({"linha": num, "antes": s, "depois": tit[0],
                                 "op": "titulo", "distancia": tit[1]})
                    i += 1
                    continue
            decisoes.append((i, 1, None))
            i += 1
        partes: list[str] = []
        cursor = 0
        for j, consumo, novo in decisoes:
            t = toks[j]
            partes.append(linha[cursor:t.start()])
            partes.append(t.group(0) if novo is None else novo)
            cursor = toks[j + consumo - 1].end()
        partes.append(linha[cursor:])
        linhas_out.append("".join(partes))
    return "\n".join(linhas_out), subs, tokens_lidos, len(linhas_out)


def _contar_regressoes_estimadas(subs: list[dict]) -> int:
    """G5/L3 — transparência (R29): substituições cuja FONTE contém palavra
    PT/EN comum da blocklist são contadas como regressão estimada — BILINGUE
    desde a engorda V3 (it/we/an/run/need/most/show/okay/... entraram na
    blocklist: a métrica contava 6 das 15 regressões EN medidas no
    gm-tV4VJpnXbPs porque era cega para function words EN).
    Falso-positivo conhecido e documentado: 'vi ram'->VRAM conta 1 ('vi' é PT
    comum) e 'run id'->RunID conta 1 ('run' é EN comum) — é estimativa para
    auditoria, não gate."""
    n = 0
    for s in subs:
        if any(norm_key(tok) in BLOCKLIST for tok in RE_TOKEN.findall(s["antes"])):
            n += 1
    return n


def _cmd_build(args: argparse.Namespace) -> int:
    globs = [g.strip() for g in args.fontes.split(",") if g.strip()]
    g, _reconstruido = glossario_atual(Path(args.saida), globs, forcar=True)
    n_termos = len(g["termos"])
    n_flags = len(g["flags"])
    print(f"glossario: {n_termos} termos + {n_flags} flags de "
          f"{g['_meta']['total_fontes']} fontes -> {args.saida}", file=sys.stderr)
    return 0


def _cmd_corrigir(args: argparse.Namespace) -> int:
    import mecanica  # gate do quarteto: valida o relatório antes de imprimir

    ent = Path(args.entrada)
    if not ent.is_file():
        print(f"ERRO: entrada nao existe: {ent}", file=sys.stderr)
        return 2
    texto = ent.read_text(encoding="utf-8", errors="replace")
    globs = [g.strip() for g in args.fontes.split(",") if g.strip()]
    g, reconstruido = glossario_atual(Path(args.glossario), globs)
    idioma, _stats = detectar_idioma(texto)   # L1: gate antes de qualquer sub
    modo = _modo_de_idioma(idioma)
    # V1.3 (2): pass titles.tsv — proper nouns do título DO PRÓPRIO vídeo
    # entram no glossário DESTA correção (efêmero; o cache nunca persiste
    # nomes de título). A ligação arquivo↔título vai no relatório.
    nomes_titulo, tsv = _nomes_do_titles(ent, g["termos"])
    titulo_fonte = str(tsv) if tsv else ""
    termos_local = dict(g["termos"])
    if nomes_titulo:
        termos_local.update(nomes_titulo)
    novo, subs, tokens, linhas = corrigir_texto(texto, termos_local, modo=modo,
                                               nomes_titulo=nomes_titulo)
    regressoes = _contar_regressoes_estimadas(subs)
    nao_resolvidos = _detectar_nao_resolvidos(novo, termos_local)

    corr_path = ent.with_name(ent.stem + ".corrigido.txt")
    diff_path = ent.with_name(ent.stem + ".diff")
    corr_path.write_text(novo, encoding="utf-8")
    diff = "\n".join(difflib.unified_diff(
        texto.split("\n"), novo.split("\n"),
        fromfile=str(ent), tofile=str(corr_path), lineterm=""))
    diff_path.write_text(diff + "\n", encoding="utf-8")
    for s in subs:
        print(f"L{s['linha']}: '{s['antes']}' -> '{s['depois']}' "
              f"({s['op']}, d={s['distancia']})", file=sys.stderr)

    rel = {
        "ferramenta": "glossario",
        "arquivo": str(ent),
        "titulo_fonte": titulo_fonte,
        "substituicoes": subs,
        "termo_nao_resolvido": nao_resolvidos,
        "metricas": {"tokens_lidos": tokens, "substituicoes": len(subs),
                     "regressoes_estimadas": regressoes,
                     "termos": len(termos_local), "linhas": linhas,
                     "glossario_reconstruido": reconstruido,
                     "idioma_detectado": idioma, "modo": modo},
    }
    mecanica.Relatorio.model_validate(rel)  # inválido => explode aqui, não no consumidor
    if args.json:
        print(json.dumps(rel, ensure_ascii=False))
    else:
        print(diff)
    extra = f" | titles.tsv: {len(nomes_titulo)} nomes ({titulo_fonte})" \
        if nomes_titulo else ""
    print(f"[glossario] idioma={idioma} modo={modo}: {len(subs)} substituicoes "
          f"({regressoes} regressoes estimadas) + {len(nao_resolvidos)} "
          f"termo_nao_resolvido em {tokens} tokens "
          f"({len(termos_local)} termos no glossario){extra} -> {corr_path} + {diff_path}",
          file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="glossario.py",
        description="GLOSSARIO-VAULT: corrige termos tecnicos perdidos pelo ASR "
                    "usando glossario extraido do vault (FORJA #9, cruzamento-asr)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="constroi/reconstroi o glossario do vault")
    b.add_argument("--saida", default=str(GLOSSARIO_PADRAO),
                   help=f"caminho do cache JSON (padrao: {GLOSSARIO_PADRAO})")
    b.add_argument("--fontes", default=",".join(GLOBS_PADRAO),
                   help="globs separados por virgula (padrao: vault + skills)")
    b.set_defaults(fn=_cmd_build)

    c = sub.add_parser("corrigir", help="corrige um .txt de transcricao")
    c.add_argument("entrada", help="arquivo .txt (ou .srt) a corrigir")
    c.add_argument("--glossario", default=str(GLOSSARIO_PADRAO),
                   help="cache do glossario (reconstruido em caso de drift)")
    c.add_argument("--fontes", default=",".join(GLOBS_PADRAO),
                   help="globs das fontes, caso o cache precise de rebuild")
    c.add_argument("--json", action="store_true",
                   help="imprime o relatorio estrito (validado no mecanica.py)")
    c.set_defaults(fn=_cmd_corrigir)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
