#!/usr/bin/env python3
"""catalog.py — catálogo de tools do benchmark de agente (task W5-JEV-AGENT-BATTERY).

Adaptado de github.com/vinilana/jev-eval-agent (MIT), agent/lib/catalog.ts.
O original expõe 100 tools; aqui são 43 (desvio consciente: as 37 que as 6
tasks exigem — famílias required + distratores — mais 6 plausíveis para
contexto; ver tasks.py). As DESCRIÇÕES são em PT-BR (o usuário do benchmark
é brasileiro) e preservam as distinções semânticas que os distratores testam
(ex.: calendar_create_meeting vs calendar_create_event vs calendar_block_time;
email_send vs email_send_later vs email_draft; flights_book vs flights_hold).

Cada tool é dado puro: nome, categoria, descrição, spec de args e executor
mock determinístico sobre world.py — a MESMA fonte de verdade alimenta o
modo llm-direct (catálogo inteiro no prompt) e o modo jev-classifier
(critérios choice do JEV), mantendo os dois ramos idênticos exceto por quem
escolhe a tool (doutrina do repo oficial).

Stdlib pura, zero dependências. Executores são lenientes com tipos numéricos
vindos como string ("300" → 300) para não gerar falhas espúrias com modelos
locais pequenos — desvio consciente e documentado em relação ao zod original.
"""
import world as W


class ToolError(Exception):
    """Erro de execução da tool (arg obrigatório ausente, tipo incorrigível,
    id inexistente). A chamada conta como failedToolCall — nunca derruba a run."""


def _req(args, names):
    """Valida presença dos args obrigatórios (espelha o z.object do original)."""
    for n in names:
        if args.get(n) is None:
            raise ToolError(f"argumento obrigatório ausente: {n}")


def _coerce(args, spec):
    """Coerção leve: strings numéricas → int/float/bool quando o spec pedir."""
    out = dict(args)
    for name, meta in spec.items():
        t = meta.get("type")
        v = out.get(name)
        if v is None or not isinstance(v, str):
            continue
        try:
            if t == "int":
                out[name] = int(float(v))
            elif t == "float":
                out[name] = float(v)
            elif t == "bool":
                out[name] = v.strip().lower() in ("true", "sim", "1", "yes")
        except (TypeError, ValueError):
            raise ToolError(f"argumento {name} não é um {t} válido: {v!r}")
    return out


def _round2(x):
    return round(x + 1e-9, 2)


TOOLS = []


def tool(category, name, description, args_spec, run):
    """args_spec: dict ordenado {arg: {"type": ..., "required": bool, "desc": ...}}."""
    TOOLS.append({"name": name, "category": category, "description": description,
                  "args": args_spec, "run": run})


_BY_NAME = {}


def _index():
    _BY_NAME.clear()
    for t in TOOLS:
        _BY_NAME[t["name"]] = t


# spec shorthands
def _s(t, req=True, d=""):
    return {"type": t, "required": req, "desc": d}


# ═══ Calendar (6) ══════════════════════════════════════════════════════════════
tool("calendar", "calendar_list_events",
     "Lista eventos da agenda num intervalo de datas (padrão: hoje). Use para ver o que está marcado num dado dia.",
     {"start_date": _s("str", False), "end_date": _s("str", False)},
     lambda a: {"range": {"start": a.get("start_date") or W.TODAY,
                          "end": a.get("end_date") or a.get("start_date") or W.TODAY},
                "events": [e for e in W.EVENTS
                           if e["date"] >= (a.get("start_date") or W.TODAY)
                           and e["date"] <= (a.get("end_date") or a.get("start_date") or W.TODAY)]})

tool("calendar", "calendar_search_events",
     "Busca eventos da agenda por palavra-chave (título, participante, local) em todas as datas.",
     {"query": _s("str")},
     lambda a: (_req(a, ["query"]), {"events": [e for e in W.EVENTS
                if W.norm(a["query"]) in W.norm(e["title"])
                or any(W.norm(a["query"]) in W.norm(x) for x in e["attendees"])
                or W.norm(a["query"]) in W.norm(e["location"])]})[1])

tool("calendar", "calendar_create_event",
     "Cria um novo evento na agenda com título, data, horário de início/fim e, opcionalmente, local e participantes. Para um evento sem convidados.",
     {"title": _s("str"), "date": _s("str"), "start_time": _s("str"),
      "end_time": _s("str", False), "location": _s("str", False),
      "attendees": _s("list", False), "calendar": _s("str", False)},
     lambda a: (_req(a, ["title", "date", "start_time"]),
                {"ok": True, "event": {"id": W.next_id("ev"), "title": a["title"],
                                       "date": a["date"], "start_time": a["start_time"],
                                       "end_time": a.get("end_time") or "",
                                       "location": a.get("location"),
                                       "attendees": a.get("attendees") or [],
                                       "calendar": a.get("calendar") or "Pessoal"}})[1])

tool("calendar", "calendar_create_meeting",
     "Agenda uma reunião COM outras pessoas: cria o evento, gera link de vídeo e envia convites por email aos participantes. Para evento sem convidados use calendar_create_event.",
     {"title": _s("str"), "date": _s("str"), "start_time": _s("str"),
      "duration_minutes": _s("int"), "attendee_emails": _s("list"),
      "agenda": _s("str", False)},
     lambda a: (_req(a, ["title", "date", "start_time", "duration_minutes", "attendee_emails"]),
                {"ok": True, "event": {"id": W.next_id("ev"), "title": a["title"],
                                      "date": a["date"], "start_time": a["start_time"],
                                      "duration_minutes": a["duration_minutes"],
                                      "attendee_emails": a["attendee_emails"],
                                      "agenda": a.get("agenda"),
                                      "video_link": "https://meet.example.com/abc-defg-hij",
                                      "invites_sent": a["attendee_emails"]}})[1])

tool("calendar", "calendar_block_time",
     "Bloqueia um intervalo na própria agenda do usuário como ocupado (foco, viagem, fora do escritório), sem participantes e sem convites. Não é para reuniões com outras pessoas.",
     {"label": _s("str"), "date": _s("str"), "start_time": _s("str"),
      "end_time": _s("str"), "calendar": _s("str", False)},
     lambda a: (_req(a, ["label", "date", "start_time", "end_time"]),
                {"ok": True, "block": {"id": W.next_id("blk"), "label": a["label"],
                                       "date": a["date"], "start_time": a["start_time"],
                                       "end_time": a["end_time"],
                                       "calendar": a.get("calendar") or "Pessoal"}})[1])

tool("calendar", "calendar_find_free_slot",
     "Encontra horários livres de uma duração numa data, respeitando os eventos existentes.",
     {"date": _s("str"), "duration_minutes": _s("int"),
      "earliest": _s("str", False), "latest": _s("str", False)},
     lambda a: (_req(a, ["date", "duration_minutes"]),
                {"date": a["date"], "duration_minutes": a["duration_minutes"],
                 "slots": [{"start": "08:00", "end": "09:30"},
                           {"start": "11:00", "end": "12:30"},
                           {"start": "15:00", "end": "18:00"}]})[1])

# ═══ Email (4) ════════════════════════════════════════════════════════════════
tool("email", "email_send",
     "Envia um novo email AGORA para um ou mais destinatários com assunto e corpo.",
     {"to": _s("list", d="endereços de email"), "subject": _s("str"),
      "body": _s("str"), "cc": _s("list", False)},
     lambda a: (_req(a, ["to", "subject", "body"]),
                {"ok": True, "message_id": W.next_id("em"), "sent_to": a["to"],
                 "subject": a["subject"]})[1])

tool("email", "email_reply",
     "Responde um thread de email existente pelo id do email.",
     {"email_id": _s("str"), "body": _s("str"), "reply_all": _s("bool", False)},
     lambda a: (_req(a, ["email_id", "body"]),
                {"ok": True, "message_id": W.next_id("em"),
                 "in_reply_to": a["email_id"]})[1])

tool("email", "email_send_later",
     "Agenda um email para ser enviado automaticamente numa data e hora FUTURAS (não agora). Para enviar imediatamente use email_send.",
     {"to": _s("list"), "subject": _s("str"), "body": _s("str"),
      "send_date": _s("str"), "send_time": _s("str")},
     lambda a: (_req(a, ["to", "subject", "body", "send_date", "send_time"]),
                {"ok": True, "scheduled_id": W.next_id("sem"),
                 "send_at": a["send_date"] + "T" + a["send_time"], "to": a["to"]})[1])

tool("email", "email_draft",
     "Salva um email como rascunho SEM enviar. Para enviar agora use email_send; para agendar use email_send_later.",
     {"to": _s("list", False), "subject": _s("str"), "body": _s("str")},
     lambda a: (_req(a, ["subject", "body"]),
                {"ok": True, "draft_id": W.next_id("dr"), "subject": a["subject"]})[1])

# ═══ Lembretes & alarme (3) ═══════════════════════════════════════════════════
tool("reminders", "reminder_create",
     "Cria um lembrete que notifica o usuário numa DATA E HORA específicas (opcionalmente repetindo).",
     {"text": _s("str"), "date": _s("str"), "time": _s("str"),
      "repeat": _s("str", False, "none|daily|weekly|monthly")},
     lambda a: (_req(a, ["text", "date", "time"]),
                {"ok": True, "reminder": {"id": W.next_id("r"), "text": a["text"],
                                          "date": a["date"], "time": a["time"],
                                          "repeat": a.get("repeat") or "none"}})[1])

tool("reminders", "reminder_create_location",
     "Cria um lembrete por LOCAL que dispara quando o usuário CHEGA a ou SAI de um lugar (casa, trabalho, endereço). Para lembrete por data/hora use reminder_create.",
     {"text": _s("str"), "place": _s("str", d="ex.: 'casa', 'trabalho' ou endereço"),
      "trigger": _s("str", False, "arrive|leave")},
     lambda a: (_req(a, ["text", "place"]),
                {"ok": True, "reminder": {"id": W.next_id("rl"), "text": a["text"],
                                          "place": a["place"],
                                          "trigger": a.get("trigger") or "arrive"}})[1])

tool("reminders", "alarm_set",
     "Configura um despertador para uma hora (opcionalmente repetindo em dias úteis).",
     {"time": _s("str"), "label": _s("str", False),
      "repeat_weekdays": _s("bool", False)},
     lambda a: (_req(a, ["time"]),
                {"ok": True, "alarm_id": W.next_id("al"), "time": a["time"],
                 "label": a.get("label")})[1])

# ═══ Voos (3) ═════════════════════════════════════════════════════════════════
tool("travel", "flights_search",
     "Busca voos disponíveis entre duas cidades/aeroportos numa data, com preços e horários. Use antes de reservar.",
     {"from": _s("str", d="origem (cidade ou código IATA)"), "to": _s("str"),
      "date": _s("str"), "max_price_brl": _s("float", False),
      "earliest_departure": _s("str", False), "latest_departure": _s("str", False)},
     lambda a: (_req(a, ["from", "to", "date"]),
                {"query": {k: a.get(k) for k in ("from", "to", "date", "max_price_brl",
                                                 "earliest_departure", "latest_departure")},
                 "flights": [f for f in W.FLIGHTS_FRIDAY
                             if (not a.get("earliest_departure")
                                 or f["departs"] >= a["earliest_departure"])
                             and (not a.get("latest_departure")
                                  or f["departs"] <= a["latest_departure"])
                             and (not a.get("max_price_brl")
                                  or f["priceBRL"] <= a["max_price_brl"])]})[1])

tool("travel", "flights_book",
     "Compra e confirma um voo específico pelo id do voo (de flights_search) para o usuário.",
     {"flight_id": _s("str"), "passenger_name": _s("str", False),
      "seat_preference": _s("str", False, "window|aisle|any")},
     lambda a: (_req(a, ["flight_id"]),
                (lambda f: {"ok": True, "booking_code": "ABC123",
                             "passenger": a.get("passenger_name") or W.USER["name"],
                             "flight": f} if f else
                {"ok": False, "error": "flight_not_found"})
                (next((f for f in W.FLIGHTS_FRIDAY if f["id"] == a["flight_id"]), None)))[1])

tool("travel", "flights_hold",
     "Coloca um voo em espera (reserva a poltrona por 24h SEM pagar) pelo id do voo. Use quando o usuário pedir para segurar um voo sem pagar. Para pagar e confirmar use flights_book.",
     {"flight_id": _s("str"), "passenger_name": _s("str", False)},
     lambda a: (_req(a, ["flight_id"]),
                (lambda f: {"ok": True, "hold_code": "HLD-4471",
                            "expires_at": "2026-09-18T02:00:00",
                            "passenger": a.get("passenger_name") or W.USER["name"],
                            "flight": f} if f else
                {"ok": False, "error": "flight_not_found"})
                (next((f for f in W.FLIGHTS_FRIDAY if f["id"] == a["flight_id"]), None)))[1])

# ═══ Hotéis & deslocamento (4) ════════════════════════════════════════════════
tool("travel", "hotels_search",
     "Busca hotéis numa CIDADE para um intervalo de datas.",
     {"city": _s("str"), "check_in": _s("str"), "check_out": _s("str"),
      "max_price_per_night_brl": _s("float", False)},
     lambda a: (_req(a, ["city", "check_in", "check_out"]),
                {"hotels": [h for h in W.HOTELS
                            if W.norm(a["city"]) in W.norm(h["city"])
                            and (not a.get("max_price_per_night_brl")
                                 or h["pricePerNightBRL"] <= a["max_price_per_night_brl"])]})[1])

tool("travel", "hotels_search_nearby",
     "Busca hotéis num RAIO de um endereço ou local específico (ex.: perto do local da reunião). Para busca por cidade use hotels_search.",
     {"near": _s("str", d="endereço ou local"), "check_in": _s("str"),
      "check_out": _s("str"), "max_distance_km": _s("float", False),
      "max_price_per_night_brl": _s("float", False)},
     lambda a: (_req(a, ["near", "check_in", "check_out"]),
                {"near": a["near"],
                 "hotels": [dict(h, distance_km_from_near=h["distanceKm"]) for h in W.HOTELS
                            if (not a.get("max_distance_km")
                                or h["distanceKm"] <= a["max_distance_km"])
                            and (not a.get("max_price_per_night_brl")
                                 or h["pricePerNightBRL"] <= a["max_price_per_night_brl"])]})[1])

tool("travel", "hotels_book",
     "Reserva um hotel pelo id do hotel para um intervalo de datas.",
     {"hotel_id": _s("str"), "check_in": _s("str"), "check_out": _s("str"),
      "guests": _s("int", False)},
     lambda a: (_req(a, ["hotel_id", "check_in", "check_out"]),
                {"ok": True, "confirmation": "HTL-7781", "hotel_id": a["hotel_id"],
                 "check_in": a["check_in"], "check_out": a["check_out"],
                 "guests": a.get("guests")})[1])

tool("travel", "ride_request",
     "Pede um carro (Uber/99) de um ponto de partida até um destino.",
     {"pickup": _s("str"), "destination": _s("str"),
      "when": _s("str", False, "'now' ou datetime ISO")},
     lambda a: (_req(a, ["pickup", "destination"]),
                {"ok": True, "ride_id": W.next_id("ride"), "eta_minutes": 6,
                 "pickup": a["pickup"], "destination": a["destination"]})[1])

# ═══ Finanças (4) ═════════════════════════════════════════════════════════════
def _run_expenses_summary(a):
    _req(a, [])
    m = a.get("month") or W.month_of(W.TODAY)
    txs = [t for t in W.TRANSACTIONS
           if W.month_of(t["date"]) == m
           and (not a.get("category") or W.same_category(t["category"], a["category"]))]
    by = {}
    for t in txs:
        by[t["category"]] = _round2(by.get(t["category"], 0.0) + t["amountBRL"])
    return {"month": m, "category": a.get("category"),
            "total_brl": _round2(sum(t["amountBRL"] for t in txs)),
            "by_category": by, "budgets": W.BUDGETS}


tool("finance", "expenses_summary",
     "Total de gastos POR CATEGORIA num período (padrão: mês atual). Use para responder 'quanto eu gastei com X'.",
     {"month": _s("str", False, "YYYY-MM, padrão mês atual"),
      "category": _s("str", False)},
     _run_expenses_summary)

tool("finance", "expenses_summary_by_merchant",
     "Total de gastos POR ESTABELECIMENTO num período, opcionalmente dentro de uma categoria (ex.: em quais restaurantes mais gastou). Para totais por categoria use expenses_summary.",
     {"month": _s("str", False), "category": _s("str", False)},
     lambda a: (lambda m: {"month": m, "category": a.get("category") or "all",
                "by_merchant": sorted(
                    ({"merchant": k, "total_brl": v} for k, v in
                     _merchant_totals(m, a.get("category")).items()),
                    key=lambda x: -x["total_brl"])})(a.get("month") or W.month_of(W.TODAY)))


def _merchant_totals(month, category):
    by = {}
    for t in W.TRANSACTIONS:
        if W.month_of(t["date"]) == month and (not category
                                                or W.same_category(t["category"], category)):
            by[t["merchant"]] = _round2(by.get(t["merchant"], 0.0) + t["amountBRL"])
    return by


tool("finance", "transactions_list",
     "Lista transações individuais do banco/cartão num período, com filtros opcionais por categoria ou estabelecimento.",
     {"month": _s("str", False), "category": _s("str", False),
      "merchant": _s("str", False)},
     lambda a: {"transactions": [t for t in W.TRANSACTIONS
                if (not a.get("month") or W.month_of(t["date"]) == a["month"])
                and (not a.get("category")
                     or W.same_category(t["category"], a["category"]))
                and (not a.get("merchant")
                     or W.norm(a["merchant"]) in W.norm(t["merchant"]))]})

tool("finance", "budget_get",
     "Obtém os limites de orçamento mensal por categoria (e o limite de uma categoria específica).",
     {"category": _s("str", False)},
     lambda a: ({"budgets": {a["category"]: next(
        (v for k, v in W.BUDGETS.items() if W.same_category(k, a["category"])), None)}}
        if a.get("category") else {"budgets": W.BUDGETS}))

# ═══ Tarefas (3) ══════════════════════════════════════════════════════════════
tool("tasks", "task_list",
     "Lista tarefas pendentes, com filtros opcionais por lista, status ou data limite.",
     {"list": _s("str", False), "include_done": _s("bool", False),
      "due_before": _s("str", False)},
     lambda a: {"tasks": [t for t in W.TASKS
                if (not a.get("list") or W.norm(t["list"]) == W.norm(a["list"]))
                and (a.get("include_done") or not t["done"])
                and (not a.get("due_before") or t["due"] <= a["due_before"])]})

tool("tasks", "task_create",
     "Cria uma tarefa (to-do) avulsa com data limite, prioridade e lista opcionais.",
     {"title": _s("str"), "due_date": _s("str", False),
      "priority": _s("str", False, "low|medium|high"), "list": _s("str", False),
      "notes": _s("str", False)},
     lambda a: (_req(a, ["title"]),
                {"ok": True, "task": {"id": W.next_id("t"), "title": a["title"],
                                      "done": False, "due": a.get("due_date"),
                                      "priority": a.get("priority"),
                                      "list": a.get("list")}})[1])

tool("tasks", "task_create_subtask",
     "Cria uma subtarefa DENTRO de uma tarefa pai existente (requer o id da tarefa pai). Para tarefa avulsa use task_create.",
     {"parent_task_id": _s("str"), "title": _s("str"), "due_date": _s("str", False),
      "priority": _s("str", False)},
     lambda a: (_req(a, ["parent_task_id", "title"]),
                (lambda pai: {"ok": True, "subtask": {"id": W.next_id("st"),
                                                      "parent_task_id": a["parent_task_id"],
                                                      "parent_title": pai["title"] if pai else None,
                                                      "title": a["title"],
                                                      "due": a.get("due_date"),
                                                      "priority": a.get("priority")}}
                 if pai else {"ok": False, "error": "parent_task_not_found"})
                (next((t for t in W.TASKS if t["id"] == a["parent_task_id"]), None)))[1])

# ═══ Mensagens (3) ════════════════════════════════════════════════════════════
tool("messaging", "message_send",
     "Envia uma mensagem instantânea (WhatsApp/SMS/Telegram) para um contato ou número. Também usada para mandar um resumo ao próprio usuário (to='me').",
     {"to": _s("str", d="nome do contato, telefone, ou 'me'"), "text": _s("str"),
      "channel": _s("str", False, "whatsapp|sms|telegram")},
     lambda a: (_req(a, ["to", "text"]),
                {"ok": True, "message_id": W.next_id("m"), "to": a["to"],
                 "channel": a.get("channel") or "whatsapp"})[1])

tool("messaging", "message_send_group",
     "Envia uma mensagem instantânea para um GRUPO pelo nome do grupo (várias pessoas de uma vez). Para um destinatário use message_send.",
     {"group": _s("str"), "text": _s("str"), "channel": _s("str", False)},
     lambda a: (_req(a, ["group", "text"]),
                {"ok": True, "message_id": W.next_id("gm"), "group": a["group"]})[1])

tool("messaging", "message_schedule",
     "Agenda uma mensagem instantânea para ser enviada DEPOIS numa data/hora específicas.",
     {"to": _s("str"), "text": _s("str"), "date": _s("str"), "time": _s("str")},
     lambda a: (_req(a, ["to", "text", "date", "time"]),
                {"ok": True, "scheduled_id": W.next_id("sm"), "to": a["to"],
                 "date": a["date"], "time": a["time"]})[1])

# ═══ Notas (2) ════════════════════════════════════════════════════════════════
tool("notes", "notes_create",
     "Cria uma nova nota com título e corpo em TEXTO LIVRE.",
     {"title": _s("str"), "body": _s("str")},
     lambda a: (_req(a, ["title", "body"]),
                {"ok": True, "note": {"id": W.next_id("n"), "title": a["title"],
                                      "body": a["body"]}})[1])

tool("notes", "notes_create_checklist",
     "Cria uma nota em formato CHECKLIST (cada item com checkbox). Para nota em texto livre use notes_create.",
     {"title": _s("str"), "items": _s("list", d="itens do checklist")},
     lambda a: (_req(a, ["title", "items"]),
                {"ok": True, "note": {"id": W.next_id("n"), "title": a["title"],
                                      "items": [{"text": i, "done": False}
                                                for i in a["items"]]}})[1])

# ═══ Transferências & contas (3) ══════════════════════════════════════════════
tool("finance", "transfer_money",
     "Transfere dinheiro (PIX/TED) AGORA para um contato ou chave. Para uma data futura use transfer_money_scheduled.",
     {"to": _s("str"), "amount_brl": _s("float"), "description": _s("str", False)},
     lambda a: (_req(a, ["to", "amount_brl"]),
                {"ok": True, "transfer_id": W.next_id("tr"), "to": a["to"],
                 "amount_brl": a["amount_brl"],
                 "description": a.get("description")})[1])

tool("finance", "transfer_money_scheduled",
     "Agenda uma transferência (PIX/TED) para uma data FUTURA. Para transferência imediata use transfer_money.",
     {"to": _s("str"), "amount_brl": _s("float"), "date": _s("str"),
      "description": _s("str", False)},
     lambda a: (_req(a, ["to", "amount_brl", "date"]),
                {"ok": True, "scheduled_transfer_id": W.next_id("str"), "to": a["to"],
                 "amount_brl": a["amount_brl"], "date": a["date"],
                 "description": a.get("description")})[1])

tool("finance", "bill_pay",
     "Paga uma conta pelo id da conta.",
     {"bill_id": _s("str"), "amount_brl": _s("float", False)},
     lambda a: (_req(a, ["bill_id"]),
                {"ok": True, "paid": a["bill_id"], "receipt": W.next_id("rc")})[1])

# ═══ Contatos (2) ═════════════════════════════════════════════════════════════
tool("contacts", "contacts_search",
     "Busca contatos por nome, email ou empresa. Use para achar o email ou telefone de alguém.",
     {"query": _s("str")},
     lambda a: (_req(a, ["query"]), {"contacts": W.find_contact(a["query"])})[1])

tool("contacts", "contacts_search_by_company",
     "Lista todos os contatos que trabalham numa EMPRESA. Para achar uma pessoa por nome/email use contacts_search.",
     {"company": _s("str")},
     lambda a: (_req(a, ["company"]),
                {"contacts": [c for c in W.CONTACTS
                              if W.norm(a["company"]) in norm_company(c)]})[1])


def norm_company(c):
    return W.norm(c.get("company") or "")


# ═══ Utilidades & extras plausíveis (6) ═══════════════════════════════════════
tool("info", "weather_get",
     "Tempo atual para uma cidade.",
     {"city": _s("str", False)},
     lambda a: (lambda c: dict({"city": c},
                **W.WEATHER.get(c, {"tempC": 25, "condition": "Ensolarado",
                                    "rainPct": 5})))(a.get("city") or W.USER["homeCity"]))

tool("info", "web_search",
     "Busca na web para informações não cobertas por outras ferramentas.",
     {"query": _s("str")},
     lambda a: (_req(a, ["query"]),
                {"query": a["query"],
                 "results": [{"title": "Resultado para " + a["query"],
                              "url": "https://example.com", "snippet": "…"}]})[1])

tool("info", "timer_set",
     "Inicia um timer de contagem regressiva de N minutos.",
     {"minutes": _s("float"), "label": _s("str", False)},
     lambda a: (_req(a, ["minutes"]),
                {"ok": True, "timer_id": W.next_id("tm"), "minutes": a["minutes"],
                 "label": a.get("label")})[1])

tool("info", "news_headlines",
     "Manchetes de notícias recentes, opcionalmente por tema.",
     {"topic": _s("str", False), "limit": _s("int", False)},
     lambda a: {"topic": a.get("topic") or "geral",
                "headlines": ["Banco Central mantém Selic",
                              "Nova linha do metrô inaugurada",
                              "Seleção convocada para amistosos"][:a.get("limit") or 3]})

tool("info", "currency_convert",
     "Converte um valor entre moedas com a cotação de hoje.",
     {"amount": _s("float"), "from": _s("str"), "to": _s("str")},
     lambda a: (_req(a, ["amount", "from", "to"]),
                {"amount": a["amount"], "from": a["from"], "to": a["to"],
                 "rate": 5.32, "result": _round2(a["amount"] * 5.32)})[1])

tool("shopping", "food_order",
     "Pede entrega de comida de um restaurante (estilo iFood).",
     {"restaurant": _s("str"), "items": _s("list"), "address": _s("str", False)},
     lambda a: (_req(a, ["restaurant", "items"]),
                {"ok": True, "order_id": W.next_id("food"), "eta_minutes": 40,
                 "restaurant": a["restaurant"], "items": a["items"]})[1])

_index()


# ═══ API do catálogo ══════════════════════════════════════════════════════════
def get_tool(name):
    """Spec da tool ou None se desconhecida (o chamador decide como contar)."""
    return _BY_NAME.get(name)


def tool_names():
    return [t["name"] for t in TOOLS]


def run_tool(name, args):
    """Executa uma tool pelo nome. Levanta ToolError em falha de validação.
    Nunca deve ser chamada com tool desconhecida sem checar antes."""
    spec = _BY_NAME.get(name)
    if spec is None:
        raise ToolError(f"tool desconhecida: {name}")
    return spec["run"](_coerce(dict(args or {}), spec["args"]))


def args_signature(spec):
    """Renderização compacta dos args para prompts: 'to(list, obrigatório), …'"""
    parts = []
    for k, m in spec["args"].items():
        tag = k + "(" + m["type"] + (", obrigatório)" if m["required"] else ")")
        if m.get("desc"):
            tag += "  # " + m["desc"]
        parts.append(tag)
    return ", ".join(parts) if parts else "(sem argumentos)"
