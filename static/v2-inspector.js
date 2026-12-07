"use strict";

const studioViews = (() => {
  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text != null) element.textContent = text;
    if (className) element.className = className;
    return element;
  }

  const unavailable = "Unavailable";
  const pretty = (value) => typeof value === "string" ? value || '""' : JSON.stringify(value, null, 2) ?? unavailable;
  const empty = (text) => node("p", text, "empty");
  const amount = (value) => Number.isSafeInteger(value) ? value.toLocaleString("en-US") + " rial" : unavailable;

  function detail(title, content, open = false) {
    const element = node("details");
    element.open = open;
    const body = node("div", null, "detail-content");
    body.append(content);
    element.append(node("summary", title), body);
    return element;
  }

  function original(title, value) {
    const text = node("pre", pretty(value));
    text.tabIndex = 0;
    return detail(title, text);
  }

  function table(headings, rows) {
    const wrapper = node("div", null, "kv-wrap");
    const element = node("table");
    if (headings) {
      const head = element.createTHead().insertRow();
      for (const text of headings) {
        const cell = node("th", text);
        cell.scope = "col";
        head.append(cell);
      }
    }
    const body = element.createTBody();
    for (const values of rows) {
      const row = body.insertRow();
      values.forEach((value, index) => {
        const isLabel = !headings && index === 0;
        const cell = node(isLabel ? "th" : "td", typeof value === "string" ? value : pretty(value));
        if (isLabel) cell.scope = "row";
        row.append(cell);
      });
    }
    wrapper.append(element);
    return wrapper;
  }

  function overview(trace) {
    if (!trace) return empty("No inference recorded for this attempt.");
    if (trace.stages.reconciliation) return empty("Read-only reconciliation · no LLM inference.");
    const meta = trace.intelligence_output?.metadata;
    const records = trace.tool_records ?? [];
    const calls = trace.intelligence_output?.tool_calls;
    const status = trace.error?.code ?? trace.response?.error?.code
      ?? (records.some((record) => record.error) ? "Tool reported an error"
        : trace.stages.reconciliation ? "Reconciliation" : trace.committed_state ? "Committed" : unavailable);
    const ms = (value) => Number.isFinite(value) ? value.toLocaleString("en-US", { maximumFractionDigits: 2 }) + " ms" : null;
    const metrics = node("div", null, "metrics");
    for (const [name, value] of [
      ["Runtime", ms(trace.stages.runtime_duration_ms)], ["Ollama total", ms(meta?.total_duration_ms)],
      ["Model loading", ms(meta?.load_duration_ms)],
      ["Prompt evaluation", ms(meta?.prompt_eval_duration_ms)], ["Generation", ms(meta?.generation_duration_ms)],
      ["Prompt tokens", meta?.prompt_tokens], ["Generated tokens", meta?.completion_tokens],
      ["Inference invocations", trace.stages.inference_invocations], ["Proposed calls", calls?.length],
      ["Calls with results", calls && records.filter((record) => record.call_status === "PROCESSED").length],
      ["Rejected calls", calls && records.filter((record) => record.call_status === "REJECTED").length],
    ]) {
      const item = node("div", null, "metric");
      item.append(node("span", name), node("strong", value ?? "—"));
      metrics.append(item);
    }
    const result = node("div");
    result.append(node("span", status, "badge"), metrics);
    const failure = trace.stages.provider_failure;
    if (failure) result.append(detail("Provider completion evidence", table(null, [
      ["Done", failure.done ?? unavailable], ["Done reason", failure.done_reason ?? unavailable],
      ["Output token budget", failure.output_token_budget ?? unavailable], ["Generated tokens", failure.generated_tokens ?? unavailable],
      ["Thinking present", failure.has_thinking ?? unavailable], ["Content present", failure.has_content ?? unavailable],
      ["Native tool calls present", failure.has_tool_calls ?? unavailable],
    ]), true));
    const policy = trace.stages.response_policy;
    if (policy) {
      result.append(detail("Response policy", table(null, [
        ["Applied policy", policy.applied_policy],
        ["Native tool calls", policy.native_tool_call_count ?? unavailable],
        ["Model-generated text", policy.model_text_disposition],
        ["Suppression reason", policy.suppression_reason ?? "—"],
        ["Backend outcomes", policy.rendered_outcomes?.join(", ") || "—"],
        ["Final rendered response", trace.response?.message ?? unavailable],
      ])));
    }
    if (trace.error?.message || trace.response?.error?.message) {
      result.append(node("p", trace.error?.message ?? trace.response.error.message, "error-text"));
    }
    return result;
  }

  function schemaType(schema) {
    if (!schema) return unavailable;
    if (schema.anyOf || schema.oneOf) return (schema.anyOf ?? schema.oneOf).map(schemaType).join(" | ");
    return schema.enum?.join(" · ") ?? schema.const ?? schema.type ?? schema.$ref?.split("/").at(-1) ?? unavailable;
  }

  function parameters(args, validated, schema) {
    const names = new Set([...Object.keys(schema?.properties ?? {}), ...Object.keys(args ?? {}),
      ...Object.keys(validated ?? {})]);
    const value = (object, name) => Object.hasOwn(object, name) ? JSON.stringify(object[name], null, 2) : "Omitted";
    if (!names.size) return empty("No parameters supplied.");
    return table(["Parameter", "Proposed", "Validated"], Array.from(names, (name) => [
      name, value(args ?? {}, name), validated == null ? "Not validated" : value(validated, name),
    ]));
  }

  function calls(trace) {
    if (!trace) return empty("No native output for this attempt.");
    const output = trace.intelligence_output;
    const container = node("div");
    if (output?.answer != null) {
      const answer = node("p", output.answer);
      answer.dir = "auto";
      container.append(detail("Model-generated answer", answer));
    }
    if (!output?.tool_calls?.length) {
      container.append(empty(output ? (output.answer ? "Answer-only response · No native tool call returned."
        : "No native tool call returned.") : "No adapted native response."));
      return container;
    }
    output.tool_calls.forEach((call, index) => {
      const card = node("article", null, "view-card");
      card.dataset.callId = call.call_id;
      const candidate = trace.tool_records?.[index];
      const record = candidate?.call_id === call.call_id && candidate.request_id === trace.request_id ? candidate : null;
      const check = trace.stages.preflight?.[index];
      const preflight = check?.call_id === call.call_id ? check : null;
      const result = record?.result;
      const taskId = record?.task_id ?? preflight?.task_id;
      const schema = trace.stages.logical_context?.tools_catalog?.find((item) => item.name === call.name)?.parameters;
      const issue = record?.error ?? result?.error;
      const bindingError = ["TASK_UNAVAILABLE", "TASK_REFERENCE_REQUIRED"].includes(preflight?.structural_or_binding_error);
      card.append(node("h4", (index + 1) + ". " + call.name),
        table(null, [
          ["Call ID", call.call_id], ["Task", taskId ?? unavailable],
          ["Structural", record?.validated_arguments != null ? "Typed arguments validated" : preflight?.structural_or_binding_error ?? "Not validated"],
          ["Task binding", taskId ?? (bindingError ? preflight.structural_or_binding_error : unavailable)],
          ["Semantic", preflight?.semantic_error ?? (preflight && !preflight.structural_or_binding_error ? "No rejection recorded" : unavailable)],
          ["Processing", record?.call_status ?? "PROPOSED"],
          ["Dispatch", result ? "Result recorded" : record?.call_status === "REJECTED"
            ? (issue?.code === "TOOL_INVOCATION_FAILED" ? "Invocation failed · Dispatch outcome unavailable"
              : "No tool result recorded") : unavailable],
        ]), parameters(call.arguments, record?.validated_arguments, schema));
      if (record?.call_status === "REJECTED" && (preflight?.structural_or_binding_error || preflight?.semantic_error
          || ["BATCH_WRITE_BLOCKED", "CONFIRMATION_REQUIRED", "TERMS_CHANGED", "STALE_STATE"].includes(issue?.code))) {
        card.append(node("p", "Not executed", "error-text"));
      }
      if (issue) card.append(node("p", issue.code + " · " + issue.message, "error-text"));
      if (preflight?.reference_resolutions?.length) {
        card.append(detail("Reference resolution", table(
          ["Field", "Effective reference", "Normalized reference", "Status", "Match", "Comparison steps", "Resolved entity"],
          preflight.reference_resolutions.map((item) => [
            item.field, item.effective_reference ?? "—", item.normalized_reference ?? "—", item.status,
            item.match_method ?? "—", item.comparison_operations?.join(" → ") || "—",
            item.entity_id ? item.entity_label + "\n" + item.entity_id : "—",
          ]),
        )));
      }
      if (preflight?.evidence || preflight?.effective_arguments || preflight?.preparation_error) {
        const evidenceSummary = preflight.evidence;
        const rows = evidenceSummary ? [
          ["Grounded", evidenceSummary.grounded.join(", ") || "None"],
          ["Missing", evidenceSummary.missing.join(", ") || "None"],
          ["Unresolved · omitted", evidenceSummary.unresolved.join(", ") || "None"],
        ] : [];
        if (preflight.preparation_eligible !== undefined) {
          rows.push(["Preparation eligible", preflight.preparation_eligible ? "Yes" : "No"]);
        }
        if (preflight.preparation_error) rows.push(["Preparation error", preflight.preparation_error]);
        const source = preflight.field_evidence?.source_reference;
        if (source?.acceptance_policy === "semantic_balance_reference") {
          rows.push(["Balance reference policy", "Forwarded for semantic resolution · no lexical span"],
            ["Lexical check", source.reason ?? unavailable]);
        } else if (source?.original !== undefined) {
          rows.push(["Observed source span", source.original],
            ["Source span offsets", source.start + "–" + source.end],
            ["Source span match", source.match_category ?? unavailable]);
        }
        const body = node("div");
        if (rows.length) body.append(table(null, rows));
        const evidenceSpans = Object.entries(preflight.field_evidence ?? {}).filter(([, match]) => !match.selection_outcome);
        if (evidenceSpans.length) body.append(detail("Evidence spans", table(
          ["Field", "Original span", "Offsets", "Comparison", "Operations or rejection"],
          evidenceSpans.map(([field, match]) => [
            field, match.original ?? "—", match.start == null ? "—" : `${match.start}–${match.end}`,
            match.match_category ?? "—", [match.comparison_operations?.join(", "), match.reason,
              match.origin_turn ? "Committed turn " + match.origin_turn : null].filter(Boolean).join(" · ") || "—",
          ]),
        )));
        for (const [field, match] of Object.entries(preflight.field_evidence ?? {})) {
          if (!match.selection_outcome) continue;
          body.append(detail("Trusted selection", table(null, [
            ["Field", field], ["Selected value", match.trusted_selected_value ?? "—"],
            ["Proposed value", match.proposed_value ?? "—"], ["Canonical value", match.canonical_value ?? "—"],
            ["Equivalence", match.equivalence_method ?? "—"],
            ["Selection check", match.selection_outcome + " · " + match.reason],
          ])));
        }
        const policy = Object.entries(preflight.argument_policy ?? {});
        if (policy.length) body.append(detail("Argument decisions", table(
          ["Field", "Decision", "Proposed", "Effective", "Reason or equivalence"],
          policy.map(([field, decision]) => [
            field, decision.classification, decision.proposed_value ?? "—", decision.effective_value ?? "—",
            [decision.reason ?? decision.equivalence_method, decision.prior_evidence_reason]
              .filter(Boolean).join(" · ") || "—",
          ]),
        )));
        if (preflight.effective_arguments) body.append(original("Effective workflow arguments", preflight.effective_arguments));
        card.append(detail("Argument grounding", body));
      }
      if (result) {
        card.append(node("span", result.status, "badge"));
        if (result.data?.kind === "conversation") {
          card.append(table(null, [["Task binding", "Stateless"], ["Conversation type", result.data.type],
            ["Workflow reply", result.data.text]]));
        }
        const destination = trace.stages["workflow_" + index]?.proposed_task?.data?.destination_collection;
        if (destination) card.append(detail("Destination collection", table(null, [
          ["Qualifier", destination.qualifier ?? "Unspecified"],
          ["Validation status", destination.status],
          ["Synthetic details", destination.synthetic_reference ? "Collected · unverified" : "Not collected"],
        ])));
        const balance = result.data?.balance ?? (result.data?.kind === "balance" ? result.data : null);
        const inquiry = loanInquiryData(result.data);
        const execution = result.data?.execution;
        const summary = trace.stages["workflow_" + index]?.prepared_summary;
        if (balance) {
          const aggregate = balance.query_type === "TOTAL" || balance.query_type === "LIST";
          const rows = [["Source", balance.source_label], [aggregate ? "Verified total" : "Balance", amount(balance.balance_rial)]];
          if (aggregate) rows.push(["Query", balance.query_type], ["Scope", balance.scope],
            ["Eligible resources", balance.resource_count], ["Unique accounts", balance.unique_account_count],
            ["Excluded resources", balance.excluded_resource_count]);
          card.append(table(null, rows));
          if (balance.items?.length) card.append(table(["Resource labels", "Balance"], balance.items.map((item) =>
            [item.label, amount(item.balance_rial)])));
        }
        if (inquiry) {
          card.append(table(null, [["Query", inquiry.query_type], ["Loan", inquiry.loan_label ?? "All loans"],
            ["Status filter", inquiry.installment_status ?? "—"], ["Count", inquiry.count ?? "—"],
            ["Outstanding debt", inquiry.debt_rial == null ? "—" : amount(inquiry.debt_rial)]]));
          const rows = loanInquiryRows(inquiry);
          if (rows.childElementCount) card.append(detail("Loan inquiry records", rows));
        }
        if (result.data?.kind === "banking_details") {
          card.append(table(null, [["Source", result.data.source_label], ["Resource type", result.data.source_type],
            ["Query", result.data.query_type], ["Identifiers", "Displayed only in the conversation UI"]]));
        }
        if (result.data?.kind === "transaction_inquiry") {
          card.append(table(null, [["Query", result.data.query_type], ["Scope", result.data.scope_label ?? "—"],
            ["Period", result.data.period_label ?? "—"], ["Direction", result.data.direction],
            ["Count", result.data.count], ["Credits", amount(result.data.credit_rial)], ["Debits", amount(result.data.debit_rial)]]));
          card.append(detail("Transaction inquiry records", transactionInquiryRows(result.data)));
        }
        if (result.required_inputs?.length) {
          card.append(table(["Required field", "Reason"], result.required_inputs.map((field) => [field.field, field.reason])));
        }
        if (summary) card.append(table(null, [
          ["Prepared source", summary.source_label], ["Prepared destination", summary.destination_label],
          ["Amount", amount(summary.operation.arguments.amount_rial)], ["Fee", amount(summary.operation.fee_rial)],
          ["Method", summary.operation.arguments.method ?? summary.operation.arguments.tool],
        ]));
        if (execution) card.append(table(null, [["Financial outcome", execution.status],
          ["Transaction", execution.transaction_id ?? unavailable]]));
        card.append(original("Original ToolResult", result));
      }
      container.append(card);
    });
    return container;
  }

  function tasks(snapshot, before) {
    if (!snapshot) return empty("No state snapshot for this attempt.");
    const result = node("div");
    const active = snapshot.tasks.filter((task) => !["COMPLETED", "CANCELLED", "FAILED"].includes(task.status));
    result.append(table(null, [["Version", snapshot.version ?? unavailable], ["Active tasks", active.length],
      ["Focus", snapshot.focus ? snapshot.focus.task_id + " · " + snapshot.focus.awaiting_field : "None"]]));
    if (!snapshot.tasks.length) result.append(empty("No tasks."));
    for (const task of snapshot.tasks) {
      const previous = before?.tasks.find((item) => item.task_id === task.task_id);
      const change = before && (!previous ? " · Added" : previous.revision !== task.revision ? " · Revision changed" : "");
      const rows = [["Task", task.task_id], ["Revision", task.revision], ["Pending", task.pending_inputs?.map((item) => item.field).join(", ") || "None recorded"],
        ["Confirmation", task.confirmation ? task.confirmation.consumed_at ? "Consumed" : "Presentation recorded" : "None recorded"],
        ["Execution", task.execution?.status ?? unavailable]];
      const partitioned = task.parameters && task.derived_parameters;
      if (!partitioned) rows.push(...Object.entries(task.data ?? {}).filter(([key]) => key !== "tool"));
      const body = node("div");
      body.append(table(null, rows));
      if (partitioned) {
        body.append(detail("User parameters", table(null, Object.entries(task.parameters)), true));
        body.append(detail("Derived parameters", table(null, Object.entries(task.derived_parameters)), true));
        if (task.data?.destination_collection) body.append(detail("Destination collection", table(null, Object.entries(task.data.destination_collection))));
      }
      if (Object.keys(task.inactive_parameters ?? {}).length) {
        body.append(detail("Inactive parameters (retained, not executed)", table(["Parameter", "Retained value", "Reason"],
          Object.entries(task.inactive_parameters).map(([field, reason]) => [field, task.data?.[field], reason])), true));
      }
      if (task.state_changes?.length) body.append(original("State changes (append-only)", task.state_changes));
      result.append(detail(task.tool + " · " + task.status + (change || ""), body));
    }
    return result;
  }

  function inputs(context, referenceOrigins = []) {
    if (!context) return empty("No model inputs recorded for this attempt.");
    const result = node("div");
    const user = node("p", context.user_request);
    user.dir = "auto";
    result.append(detail("User Request", user, true));
    const history = node("div");
    for (const entry of context.chat_history ?? []) {
      const text = node("p", entry.content);
      text.dir = "auto";
      history.append(node("h4", entry.role), text);
    }
    result.append(detail("Chat History", history.childNodes.length ? history : empty("No projected chat history.")));
    const state = context.state;
    const stateBody = node("div");
    if (state) {
      if (state.tasks?.length) {
        for (const task of state.tasks) {
          stateBody.append(detail(task.tool + " · " + task.status, table(null, [
            ["Task", task.task_id], ["Revision", task.revision],
            ["Eligible tools", task.eligible_tools?.join(", ") || unavailable],
            ["Collected values", task.collected_fields ?? {}], ["Missing", task.missing_fields?.join(", ") || "None"],
            ["Pending candidates", task.pending_candidates ?? {}], ["Inactive fields", task.inactive_fields ?? {}], ["State changes (model view)", task.state_changes ?? []],
            ["Business rejection", task.business_error ?? "—"],
            ["Unresolved", task.unresolved_fields?.join(", ") || "None"],
            ["Awaiting", task.pending_inputs?.map((item) => item.field + " · " + item.reason).join(", ")
              || task.awaiting_fields?.join(", ") || "None"],
          ])));
        }
      }
      else stateBody.append(empty("No projected tasks."));
      if (state.focus) stateBody.append(table(null, Object.entries(state.focus)));
      if (state.history_coverage && Object.keys(state.history_coverage).length) stateBody.append(detail("History coverage", table(null, Object.entries(state.history_coverage)), true));
      if (state.recent_references?.length) stateBody.append(detail("Conversation facts — selected reference groups",
        table(["Group", "Type", "Value", "Label", "Role", "Origin tool", "Task status", "Value status", "Loan scope", "Committed turn"], state.recent_references.map((item, index) =>
          [item.group ?? "—", item.type, item.value, item.label, item.role, item.tool, item.task_status ?? "—", item.value_status ?? "—", item.loan ?? "—", referenceOrigins[index] ?? "—"]))));
      if (state.selected_interaction) {
        stateBody.append(node("h4", "Selected interaction"), table(null, Object.entries(state.selected_interaction)));
      }
      if (state.confirmation_target) stateBody.append(table(null, [["Typed reply target", state.confirmation_target]]));
      if (state.unresolved_operations?.length) stateBody.append(node("h4", "Unresolved operations"),
        table(["Tool", "Task status", "Execution status"], state.unresolved_operations.map((item) =>
          [item.tool, item.status, item.execution_status ?? unavailable])));
    }
    result.append(detail("State — Actionable projection", state ? stateBody : empty(unavailable)));
    const catalog = node("div");
    for (const tool of context.tools_catalog ?? []) {
      const parameters = tool.parameters ?? {};
      const content = node("div");
      content.append(node("p", tool.description), table(["Parameter", "Type or enum", "Presence", "Description"],
        Object.entries(parameters.properties ?? {}).map(([key, schema]) => [
          key, schemaType(schema), parameters.required?.includes(key) ? "Required" : "Optional", schema.description ?? "—",
        ])), original("Original schema", parameters));
      catalog.append(detail(tool.name, content));
    }
    result.append(detail("Tools Catalog", catalog.childNodes.length ? catalog : empty("No tools supplied.")));
    if (Object.hasOwn(context, "tools_history")) {
      const tools = context.tools_history;
      result.append(detail("Tools History — Projected historical outcomes", tools.length ? table(["Tool", "Status", "Historical result", "Error"],
        tools.map((item) => [item.tool, item.status, item.result ?? unavailable, item.error_code ?? "—"]))
        : empty("No projected tool history.")));
    }
    return result;
  }

  function configuration(config, trace, capture) {
    if (!config) return empty("Configuration unavailable.");
    let sent;
    if (capture?.status === "exact") {
      try { sent = JSON.parse(capture.text); } catch { /* Exact body remains available in its own panel. */ }
    }
    const settings = config.settings;
    const generation = trace?.stages.llm_request?.generation_config;
    const options = sent?.options ?? { ...settings, temperature: generation?.temperature ?? settings.temperature,
      seed: generation?.seed ?? settings.seed, num_predict: generation?.max_output_tokens ?? settings.max_output_tokens };
    return table(null, [
      ["Source", sent ? "Captured request and provider configuration" : "Provider configuration and recorded overrides"],
      ["Model", sent?.model ?? trace?.stages.llm_request?.model ?? settings.model], ["Provider", config.provider],
      ["Base URL", settings.base_url], ["Connection", config.connection_mode === "trusted_remote" ? "Trusted internal" : "Local loopback"],
      ["Input profile", trace?.stages.input_profile ?? config.input_profile ?? unavailable],
      ["Active model inputs", (trace?.stages.logical_context ? Object.keys(trace.stages.logical_context)
        : config.active_model_inputs)?.join(", ") ?? unavailable],
      ["Tools History transmitted", trace?.stages.logical_context
        ? Object.hasOwn(trace.stages.logical_context, "tools_history") : config.transmits_tools_history ?? unavailable],
      ["Compact tool schemas", trace?.stages.input_profile
        ? trace.stages.input_profile === "compact" : config.compact_tool_schemas ?? unavailable],
      ["Serialized request bytes", trace?.stages.serialized_request_bytes ?? unavailable],
      ["Temperature", options.temperature], ["Top-p", options.top_p], ["Top-k", options.top_k], ["Min-p", options.min_p],
      ["Seed", options.seed], ["Output token budget (num_predict)", options.num_predict], ["Context window", options.num_ctx],
      ["CPU threads", options.num_thread ?? "Server-managed"], ["GPU layers", options.num_gpu ?? "Server-managed"],
      ["Keep-alive", sent?.keep_alive ?? settings.keep_alive],
      ["Timeout", settings.timeout_seconds + " s"], ["Thinking", (sent ? sent.think : settings.think) ?? "Server default (omitted)"],
    ]);
  }

  function banking(snapshot) {
    if (!snapshot) return empty("No banking snapshot available.");
    const result = node("div");
    const accounts = new Map(snapshot.accounts.map((account) => [account.account_id, account]));
    const customer = snapshot.customer;
    const balances = [...accounts.values()].map((account) => account.balance_rial);
    const total = balances.every(Number.isSafeInteger)
      ? balances.reduce((sum, value) => sum + BigInt(value), 0n).toLocaleString("en-US") + " rial" : unavailable;
    if (customer) result.append(node("h3", customer.name),
      table(null, [["Customer", customer.customer_id], ["Status", customer.status], ["Total account balance", total]]));
    if (![snapshot.accounts, snapshot.cards, snapshot.recipients, snapshot.loans, snapshot.installments,
      snapshot.transactions, snapshot.execution_status].some((records) => records.length)) {
      result.append(empty("No banking records for this synthetic customer."));
      return result;
    }
    const cardsByAccount = new Map();
    for (const card of snapshot.cards) {
      if (!cardsByAccount.has(card.account_id)) cardsByAccount.set(card.account_id, []);
      cardsByAccount.get(card.account_id).push(card);
    }
    const accountCards = node("div");
    for (const account of accounts.values()) {
      const item = node("article", null, "view-card bank-account");
      const title = node("h4", account.alias);
      title.dir = "auto";
      const linked = cardsByAccount.get(account.account_id) ?? [];
      item.append(title, table(null, [["Balance", amount(account.balance_rial)], ["Account status", account.status]]),
        linked.length ? table(["Linked card", "Masked reference", "Card status"], linked.map((card) =>
          [card.alias, card.masked_reference, card.status])) : empty("No linked cards."),
        original("Technical identities", {
          account_id: account.account_id,
          cards: linked.map((card) => ({card_id: card.card_id, account_id: card.account_id})),
        }));
      accountCards.append(item);
    }
    result.append(detail("Accounts & Linked Cards", accountCards.childElementCount ? accountCards : empty("No accounts."), true));
    const types = { card: "Card", account: "Account" };
    result.append(detail("Recipients", table(["Recipient", "Registered destinations", "Status"], snapshot.recipients.map((item) => [
      item.name, item.registered_destinations?.map((target) =>
        (target.type === "iban" ? "IBAN" : types[target.type] ?? "Settlement")
          + (target.masked_reference ? " · " + target.masked_reference : "")
          + " · " + (target.settlement === "INTERNAL" ? "Internal" : "External")
          + " · " + (target.available ? "Available" : "Unavailable")
      ).join("\n") || item.destination_type, item.active ? "Active" : "Inactive",
    ]))));
    const loans = node("div");
    for (const loan of snapshot.loans) {
      const entries = snapshot.installments.filter((item) => item.loan_id === loan.loan_id);
      loans.append(detail(loan.alias + " · " + amount(loan.remaining_debt_rial) + " · " + loan.status,
        entries.length ? table(["Amount", "Due", "Status", "Payment ref."], entries.map((item) =>
          [amount(item.amount_rial), item.due_date, item.status, item.payment_transaction_id ?? "—"])) : empty("No installments.")));
    }
    result.append(detail("Loans and Installments", loans.childElementCount ? loans : empty("No loans.")));
    const ledger = node("div");
    if (!snapshot.transactions.length) ledger.append(empty("No posted transactions."));
    for (const transaction of snapshot.transactions) {
      const op = transaction.operation;
      if (!op?.arguments) {
        const body = node("div");
        body.append(table(null, [["Transaction", transaction.transaction_id], ["Description", transaction.description],
          ["Outcome", transaction.status], ["Committed at", transaction.committed_at]]), original("Historical postings", transaction));
        ledger.append(detail(transaction.description + " · " + transaction.status, body));
        continue;
      }
      const args = op.arguments;
      const body = node("div");
      body.append(table(null, [["Transaction", transaction.transaction_id], ["Operation", args.tool],
        ["Amount", amount(args.amount_rial)], ["Fee", amount(op.fee_rial)], ["Source", args.source_account_id],
        ["Destination / Loan", args.destination_id ?? args.loan_id ?? unavailable], ["Outcome", transaction.status],
        ["Committed at", transaction.committed_at]]), original("Operation and postings", transaction));
      ledger.append(detail(args.tool + " · " + amount(args.amount_rial) + " · " + transaction.status, body));
    }
    result.append(detail("Transaction Ledger", ledger));
    const unresolved = snapshot.execution_status.filter((item) => ["PENDING", "UNKNOWN"].includes(item.status));
    if (unresolved.length) result.append(detail("Unresolved outcomes",
      table(["Operation", "Status"], unresolved.map((item) => [item.operation_id, item.status])), true));
    return result;
  }

  function bankingDetailsRows(result) {
    const body = node("div", null, "banking-resource-details");
    const labels = [["card_number", "شماره کارت"], ["cvv2", "CVV2"], ["expiry_date", "تاریخ انقضا"],
      ["account_number", "شماره حساب"], ["iban", "شماره شبا"], ["balance_rial", "موجودی"]];
    const rows = [];
    for (const [field, label] of labels) {
      const value = result[field];
      if (value == null) continue;
      if (field === "balance_rial") {
        if (Number.isSafeInteger(value)) rows.push([label, value.toLocaleString("fa-IR") + " ریال"]);
      } else if (typeof value === "string") {
        rows.push([label, field === "card_number" ? value.replace(/(.{4})(?=.)/g, "$1 ") : value]);
      }
    }
    if (!rows.length) return body;
    const view = table(null, rows);
    for (const cell of view.querySelectorAll("td")) cell.dir = "ltr";
    body.append(view);
    return body;
  }

  function transactionInquiryRows(result, persian = false) {
    const body = node("div", null, "transaction-inquiry");
    const rows = Array.isArray(result.rows) ? result.rows : [];
    if (!rows.length) return body;
    const pageSize = 10;
    let page = 0;
    const format = (value) => Number.isSafeInteger(value)
      ? (value > 0 ? "+" : "") + value.toLocaleString(persian ? "fa-IR" : "en-US") + (persian ? " ریال" : " rial") : "—";
    const show = () => {
      const first = page * pageSize;
      const last = Math.min(first + pageSize, rows.length);
      const view = table(persian ? ["تاریخ", "شرح", "حساب یا کارت", "مبلغ"] : ["Local date", "Description", "Source", "Amount"],
        rows.slice(first, last).map((item) => [item.local_date, item.description, item.source_label, format(item.signed_amount_rial)]));
      const controls = node("div", null, "transaction-pagination");
      const previous = node("button", persian ? "قبلی" : "Previous");
      const next = node("button", persian ? "بعدی" : "Next");
      previous.type = next.type = "button";
      previous.disabled = page === 0;
      next.disabled = last === rows.length;
      previous.addEventListener("click", () => { if (page > 0) { page--; show(); } });
      next.addEventListener("click", () => { if (last < rows.length) { page++; show(); } });
      const range = `${first + 1}–${last} / ${rows.length}`;
      controls.append(previous, node("span", range), next);
      body.replaceChildren(view);
      if (rows.length > pageSize) body.append(controls);
      if (result.count > rows.length) body.append(node("p", persian ? "نمایش محدود به تراکنش‌های اخیر است." : "Only the bounded recent rows are available."));
      if (result.credit_rial != null && result.direction !== "DEBIT") body.append(node("p", (persian ? "مجموع واریزی‌ها: " : "Total credits: ") + format(result.credit_rial)));
      if (result.debit_rial != null && result.direction !== "CREDIT") body.append(node("p", (persian ? "مجموع برداشت‌ها: " : "Total debits: ") + format(-result.debit_rial)));
    };
    show();
    if (persian && result.query_type !== "LATEST") {
      const disclosure = detail("مشاهده لیست تراکنش‌ها (" + rows.length.toLocaleString("fa-IR") + ")", body);
      disclosure.classList.add("transaction-disclosure");
      disclosure.dir = "rtl";
      return disclosure;
    }
    return body;
  }

  function loanInquiryData(data) {
    return data?.kind === "loan_inquiry" ? data : data?.loan_inquiry;
  }

  function loanInquiryRows(result, persian = false) {
    const body = node("div");
    if (persian) body.dir = "rtl";
    const number = (value) => value.toLocaleString(persian ? "fa-IR" : "en-US");
    const money = (value) => persian && Number.isSafeInteger(value)
      ? number(value) + " ریال" : amount(value);
    const date = (value) => persian
      ? "\u2066" + value.replace(/[0-9]/g, (digit) => "۰۱۲۳۴۵۶۷۸۹"[digit]) + "\u2069" : value;
    const statuses = { PAID: "پرداخت‌شده", UNPAID: "پرداخت‌نشده" };
    const installments = (rows, showLoan) => {
      const headings = persian ? ["مبلغ قسط", "سررسید میلادی", "وضعیت"] : ["Amount", "Due date", "Status"];
      if (showLoan) headings.unshift(persian ? "وام" : "Loan");
      return table(headings, rows.map((item) => [
        ...(showLoan ? [item.loan_label] : []),
        money(item.amount_rial), date(item.due_date), persian ? statuses[item.status] : item.status,
      ]));
    };
    if (result.loans?.length && result.query_type.startsWith("LIST_")) {
      for (const loan of result.loans) {
        const content = node("div");
        const summary = [[persian ? "بدهی باقی‌مانده" : "Outstanding debt", money(loan.remaining_debt_rial)]];
        if (Array.isArray(loan.installments)) {
          const paid = loan.installments.filter((item) => item.status === "PAID").length;
          summary.push([persian ? "تعداد کل اقساط" : "Total installments", number(loan.installments.length)],
            [persian ? "پرداخت‌شده" : "Paid", number(paid)],
            [persian ? "پرداخت‌نشده" : "Unpaid", number(loan.installments.length - paid)]);
        }
        content.append(table(null, summary));
        if (loan.installments?.length) content.append(installments(loan.installments, false));
        else if (Array.isArray(loan.installments)) {
          content.append(empty(persian ? "قسطی برای این وام ثبت نشده است." : "No installments recorded."));
        }
        body.append(detail(loan.label, content));
      }
    }
    if (result.installments?.length) {
      body.append(installments(result.installments, true));
    }
    return body;
  }

  return { node, empty, detail, table, overview, calls, tasks, inputs, configuration, banking,
    loanInquiryData, loanInquiryRows, transactionInquiryRows, bankingDetailsRows };
})();
