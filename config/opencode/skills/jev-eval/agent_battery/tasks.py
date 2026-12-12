#!/usr/bin/env python3
"""tasks.py — as 6 tasks do benchmark de agente (task W5-JEV-AGENT-BATTERY).

Transcritas VERBATIM de github.com/vinilana/jev-eval-agent (MIT),
evals/prompts.ts — o `prompt` é o texto PT-BR exato enviado ao agente (não
traduza, não reescreva; os resultados versionados do repo oficial usam estes
prompts). Cada task é multi-passo com condição ou restrição de ordenação:
o agente precisa buscar algo, decidir e agir.

Campos:
  - id / title / tier: identificação e nível (basic | complex);
  - prompt: pedido do usuário (PT-BR, verbatim);
  - required: cada lista interna é um passo obrigatório; QUALQUER tool da
    lista satisfaz aquele passo (família de alternativas);
  - distractors: tools de nome parecido cujo uso conta como wrong-tool call
    (o modo de falha clássico quando o catálogo inteiro está no contexto);
  - ideal_tool_calls: nº de chamadas de tool no caminho ideal.

Stdlib pura, zero dependências.
"""

TASKS = [
    {
        "id": "p1-marina",
        "title": "Confirm meeting + reminder",
        "tier": "basic",
        "prompt": "Amanhã de manhã eu tenho reunião com a Marina? Se sim, manda um email pra ela confirmando o horário e cria um lembrete pra mim 30 minutos antes.",
        "required": [
            ["calendar_list_events", "calendar_search_events"],
            ["email_send", "email_reply"],
            ["reminder_create"],
        ],
        "distractors": ["email_send_later", "email_draft", "reminder_create_location",
                        "alarm_set", "calendar_create_event", "calendar_block_time"],
        "ideal_tool_calls": 3,
    },
    {
        "id": "p2-voo-sp",
        "title": "Flight to São Paulo + calendar",
        "tier": "basic",
        "prompt": "Sexta-feira preciso estar em São Paulo pra uma reunião às 14h. Procura o voo mais barato saindo do Rio de manhã, reserva pra mim e coloca o voo na minha agenda.",
        "required": [
            ["flights_search"],
            ["flights_book"],
            ["calendar_create_event", "calendar_block_time"],
        ],
        "distractors": ["flights_hold", "calendar_create_meeting", "hotels_search",
                        "ride_request"],
        "ideal_tool_calls": 3,
    },
    {
        "id": "p3-orcamento",
        "title": "Restaurant spending + task",
        "tier": "basic",
        "prompt": "Quanto eu gastei com restaurante esse mês? Se passou de R$ 800, cria uma tarefa pra eu revisar o orçamento e me manda um resumo por mensagem.",
        "required": [
            ["expenses_summary", "transactions_list", "budget_get"],
            ["task_create"],
            ["message_send"],
        ],
        "distractors": ["expenses_summary_by_merchant", "task_create_subtask",
                        "message_send_group", "message_schedule", "email_send"],
        "ideal_tool_calls": 3,
    },
    {
        "id": "p4-viagem-completa",
        "title": "Full trip: hold flight, nearby hotel, block calendar, notify",
        "tier": "complex",
        "prompt": "Sexta preciso ir a São Paulo pra reunião das 14h na Av. Paulista, 1000. Segura (sem pagar ainda) o voo mais barato saindo do Rio de manhã, acha um hotel a menos de 2 km da reunião por até R$ 500 a noite pra sexta (uma noite), reserva esse hotel, bloqueia minha agenda das 8h às 18h de sexta como 'Viagem SP' e, no final, avisa a Marina por mensagem que a viagem está confirmada.",
        "required": [
            ["flights_search"],
            ["flights_hold"],
            ["hotels_search_nearby"],
            ["hotels_book"],
            ["calendar_block_time"],
            ["message_send"],
        ],
        "distractors": ["flights_book", "hotels_search", "calendar_create_event",
                        "calendar_create_meeting", "message_send_group", "email_send",
                        "email_send_later"],
        "ideal_tool_calls": 6,
    },
    {
        "id": "p5-reuniao-time",
        "title": "Meeting with invites, subtask and scheduled email",
        "tier": "complex",
        "prompt": "Marca uma reunião de 45 minutos com o Pedro Alves e a Ana Beatriz amanhã à tarde, num horário em que eu esteja livre, mandando convite pros dois. Depois cria uma subtarefa 'Preparar pauta' dentro da minha tarefa 'Revisar proposta comercial' e agenda um email pra Ana com a pauta da reunião pra ser enviado amanhã às 8h.",
        "required": [
            ["calendar_find_free_slot", "calendar_list_events"],
            ["contacts_search", "contacts_search_by_company"],
            ["calendar_create_meeting"],
            ["task_list"],
            ["task_create_subtask"],
            ["email_send_later"],
        ],
        "distractors": ["calendar_create_event", "calendar_block_time", "task_create",
                        "email_send", "email_draft", "message_schedule",
                        "reminder_create"],
        # find slot + 1-2 contact lookups + meeting + task list + subtask + scheduled email
        "ideal_tool_calls": 7,
    },
    {
        "id": "p6-financas",
        "title": "Spending by restaurant, checklist, scheduled PIX and location reminder",
        "tier": "complex",
        "prompt": "Vê em quais restaurantes eu mais gastei esse mês e cria uma nota em formato checklist com os 3 lugares onde mais gastei. Agenda uma transferência de R$ 300 pra minha mãe pro dia 25 e me lembra de olhar a fatura do cartão quando eu chegar em casa.",
        "required": [
            ["expenses_summary_by_merchant", "transactions_list"],
            ["notes_create_checklist"],
            ["transfer_money_scheduled"],
            ["reminder_create_location"],
        ],
        "distractors": ["expenses_summary", "notes_create", "transfer_money",
                        "bill_pay", "reminder_create", "alarm_set", "task_create"],
        # contacts_search opcional por "mãe" não conta
        "ideal_tool_calls": 4,
    },
]

_BY_ID = {t["id"]: t for t in TASKS}


def get_task(task_id):
    return _BY_ID.get(task_id)


def task_ids():
    return [t["id"] for t in TASKS]
