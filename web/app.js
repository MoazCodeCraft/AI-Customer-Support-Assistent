const state = {
  conversations: [],
  activeConversationId: null,
  activeConversation: null,
  pendingFeedbackMessageId: null,
};

const els = {
  tabBtns: document.querySelectorAll(".tab-btn"),
  tabPanels: document.querySelectorAll(".tab-panel"),
  providerPill: document.getElementById("provider-pill"),
  kbPill: document.getElementById("kb-pill"),
  openEscBadge: document.getElementById("open-esc-badge"),
  conversationList: document.getElementById("conversation-list"),
  newChatBtn: document.getElementById("new-chat-btn"),
  activeChatTitle: document.getElementById("active-chat-title"),
  activeChatStatus: document.getElementById("active-chat-status"),
  manualEscalateBtn: document.getElementById("manual-escalate-btn"),
  chatMessages: document.getElementById("chat-messages"),
  chatForm: document.getElementById("chat-form"),
  chatInput: document.getElementById("chat-input"),
  sendBtn: document.getElementById("send-btn"),
  escalationsList: document.getElementById("escalations-list"),
  refreshEscalationsBtn: document.getElementById("refresh-escalations-btn"),
  sandboxForm: document.getElementById("sandbox-form"),
  sandboxQuery: document.getElementById("sandbox-query"),
  sandboxResult: document.getElementById("sandbox-result"),
  addDocForm: document.getElementById("add-doc-form"),
  docCategory: document.getElementById("doc-category"),
  docFilename: document.getElementById("doc-filename"),
  docContent: document.getElementById("doc-content"),
  addDocStatus: document.getElementById("add-doc-status"),
  kbDocsList: document.getElementById("kb-docs-list"),
  analyticsKpis: document.getElementById("analytics-kpis"),
  negativeFeedbackList: document.getElementById("negative-feedback-list"),
  refreshAnalyticsBtn: document.getElementById("refresh-analytics-btn"),
  feedbackModal: document.getElementById("feedback-modal"),
  fbReason: document.getElementById("fb-reason"),
  fbComment: document.getElementById("fb-comment"),
  fbCancel: document.getElementById("fb-cancel"),
  fbSubmit: document.getElementById("fb-submit"),
};

async function api(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function bandClass(band) {
  if (band === "high") return "conf-high";
  if (band === "medium") return "conf-medium";
  return "conf-low";
}

function pct(val) {
  return `${Math.round((Number(val) || 0) * 100)}%`;
}

// Navigation tabs
els.tabBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    const target = btn.dataset.tab;
    els.tabBtns.forEach((b) => {
      const selected = b === btn;
      b.classList.toggle("active", selected);
      b.setAttribute("aria-selected", String(selected));
      b.tabIndex = selected ? 0 : -1;
    });
    els.tabPanels.forEach((p) => p.classList.toggle("active", p.id === `tab-${target}`));
    if (target === "escalations") loadEscalations();
    if (target === "knowledge") loadKnowledgeBase();
    if (target === "analytics") loadAnalytics();
  });
  btn.addEventListener("keydown", (e) => {
    const tabs = Array.from(els.tabBtns);
    const currentIndex = tabs.indexOf(btn);
    let nextIndex = currentIndex;
    if (e.key === "ArrowRight") nextIndex = (currentIndex + 1) % tabs.length;
    if (e.key === "ArrowLeft") nextIndex = (currentIndex - 1 + tabs.length) % tabs.length;
    if (e.key === "Home") nextIndex = 0;
    if (e.key === "End") nextIndex = tabs.length - 1;
    if (nextIndex !== currentIndex) {
      e.preventDefault();
      tabs[nextIndex].focus();
      tabs[nextIndex].click();
    }
  });
});

async function refreshHeaderStats() {
  const [health, escalations] = await Promise.all([api("/api/health"), api("/api/escalations")]);
  els.providerPill.textContent = `Mode: ${health.provider}`;
  els.kbPill.textContent = `KB: ${health.chunks_indexed} chunks`;
  const openCount = escalations.escalations.filter((e) => e.status === "open").length;
  els.openEscBadge.textContent = String(openCount);
  els.openEscBadge.classList.toggle("hidden", openCount === 0);
}

async function loadConversations() {
  const data = await api("/api/conversations");
  state.conversations = data.conversations;
  renderConversationList();

  if (!state.activeConversationId && state.conversations.length > 0) {
    await selectConversation(state.conversations[0].id);
  } else if (state.activeConversationId) {
    const exists = state.conversations.some((c) => c.id === state.activeConversationId);
    if (exists) {
      await selectConversation(state.activeConversationId);
    } else {
      state.activeConversationId = null;
      state.activeConversation = null;
      renderMessages();
    }
  } else {
    renderMessages();
  }
}

function renderConversationList() {
  if (state.conversations.length === 0) {
    els.conversationList.innerHTML = `<div class="muted" style="padding:8px;">No chats yet. Ask a question to begin.</div>`;
    return;
  }

  els.conversationList.innerHTML = state.conversations
    .map(
      (c) => `
      <div class="conv-item ${c.id === state.activeConversationId ? "active" : ""}">
        <button class="conv-open" data-id="${escapeHtml(c.id)}" aria-current="${c.id === state.activeConversationId ? "page" : "false"}">
          <span class="conv-copy">
            <span class="conv-title">${escapeHtml(c.title)}</span>
            <span class="conv-meta">${c.message_count} msgs &bull; ${escapeHtml(c.status)}</span>
          </span>
        </button>
        <button class="conv-del" data-del="${escapeHtml(c.id)}" title="Delete chat" aria-label="Delete ${escapeHtml(c.title)}">&times;</button>
      </div>`
    )
    .join("");

  els.conversationList.querySelectorAll(".conv-open").forEach((item) => {
    item.addEventListener("click", () => selectConversation(item.dataset.id));
  });

  els.conversationList.querySelectorAll(".conv-del").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      await api(`/api/conversations/${btn.dataset.del}`, { method: "DELETE" });
      if (state.activeConversationId === btn.dataset.del) {
        state.activeConversationId = null;
        state.activeConversation = null;
      }
      await loadConversations();
      await refreshHeaderStats();
    });
  });
}

async function selectConversation(id) {
  state.activeConversationId = id;
  state.activeConversation = await api(`/api/conversations/${id}`);
  renderConversationList();
  renderMessages();
}

function renderMessages() {
  const conv = state.activeConversation;
  if (!conv) {
    els.activeChatTitle.textContent = "New Support Chat";
    els.activeChatStatus.textContent = "active";
    els.activeChatStatus.className = "status-tag";
    els.chatMessages.innerHTML = `
      <div class="empty-state" style="margin:auto; max-width:520px; text-align:center;">
        <h3>Welcome to NovaTech Customer Support</h3>
        <p class="muted">Ask anything about NovaHub Pro setup, NovaApp, billing, refunds, shipping, warranty, or developer APIs. Follow-up questions automatically use conversation history.</p>
      </div>`;
    return;
  }

  els.activeChatTitle.textContent = conv.title;
  els.activeChatStatus.textContent = conv.status;
  els.activeChatStatus.className = `status-tag ${conv.status}`;

  if (conv.messages.length === 0) {
    els.chatMessages.innerHTML = `<div class="muted" style="margin:auto;">Send a message to start this conversation.</div>`;
    return;
  }

  els.chatMessages.innerHTML = conv.messages
    .map((m) => {
      const roleLabel =
        m.role === "user" ? "Customer" : m.role === "human_agent" ? "Human Specialist" : "Support Assistant";
      const confBadge =
        m.confidence !== null && m.confidence !== undefined
          ? `<span class="conf-badge ${bandClass(m.confidence_band)}">${escapeHtml(m.confidence_band).toUpperCase()} &bull; ${pct(m.confidence)}</span>`
          : "";

      const citationsHtml =
        m.citations && m.citations.length > 0
          ? `<div class="citations-row">${m.citations
              .slice(0, 3)
              .map(
                (c) =>
                  `<span class="citation-tag" title="${escapeHtml(c.excerpt)}">${escapeHtml(c.category)}: ${escapeHtml(c.doc_title)} &rsaquo; ${escapeHtml(c.section)} (${pct(c.score)})</span>`
              )
              .join("")}</div>`
          : "";

      const feedbackHtml =
        m.role === "assistant"
          ? `<div class="msg-footer">
              <span class="muted">${escapeHtml(m.provider || "")}${m.ticket_id ? ` &bull; Ticket ${escapeHtml(m.ticket_id)}` : ""}</span>
              <div class="feedback-btns">
                <button class="fb-btn ${m.feedback_rating === "up" ? "active-up" : ""}" data-fb="up" data-msg="${escapeHtml(m.id)}">&#128077; Helpful</button>
                <button class="fb-btn ${m.feedback_rating === "down" ? "active-down" : ""}" data-fb="down" data-msg="${escapeHtml(m.id)}">&#128078; Needs work</button>
              </div>
            </div>`
          : "";

      return `
        <article class="message ${escapeHtml(m.role)}">
          <div class="msg-top">
            <strong>${roleLabel}</strong>
            ${confBadge}
          </div>
          <div class="msg-body">${escapeHtml(m.content)}</div>
          ${citationsHtml}
          ${feedbackHtml}
        </article>`;
    })
    .join("");

  els.chatMessages.scrollTop = els.chatMessages.scrollHeight;

  // Bind feedback buttons
  els.chatMessages.querySelectorAll(".fb-btn").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const msgId = btn.dataset.msg;
      const rating = btn.dataset.fb;
      if (rating === "up") {
        await api(`/api/messages/${msgId}/feedback`, {
          method: "POST",
          body: JSON.stringify({ rating: "up" }),
        });
        await selectConversation(state.activeConversationId);
      } else {
        state.pendingFeedbackMessageId = msgId;
        els.fbComment.value = "";
        els.feedbackModal.classList.remove("hidden");
      }
    });
  });
}

async function sendChatMessage(text) {
  const clean = text.trim();
  if (!clean) return;
  els.sendBtn.disabled = true;
  els.chatInput.value = "";
  try {
    const res = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        conversation_id: state.activeConversationId,
        message: clean,
      }),
    });
    state.activeConversationId = res.conversation_id;
    await loadConversations();
    await refreshHeaderStats();
  } catch (err) {
    alert(`Error: ${err.message}`);
  } finally {
    els.sendBtn.disabled = false;
    els.chatInput.focus();
  }
}

els.chatForm.addEventListener("submit", (e) => {
  e.preventDefault();
  sendChatMessage(els.chatInput.value);
});

els.chatInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendChatMessage(els.chatInput.value);
  }
});

els.newChatBtn.addEventListener("click", async () => {
  const conv = await api("/api/conversations", {
    method: "POST",
    body: JSON.stringify({ title: "New Support Chat" }),
  });
  state.activeConversationId = conv.id;
  await loadConversations();
});

els.manualEscalateBtn.addEventListener("click", async () => {
  if (!state.activeConversationId) {
    alert("Start a conversation first before escalating.");
    return;
  }
  const reason = prompt("Optional reason for escalating to a human specialist:", "Need human assistance with this request");
  if (reason === null) return;
  await api(`/api/conversations/${state.activeConversationId}/escalate`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
  await selectConversation(state.activeConversationId);
  await refreshHeaderStats();
});

document.querySelectorAll(".prompt-chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    sendChatMessage(chip.dataset.prompt);
  });
});

// Feedback Modal
els.fbCancel.addEventListener("click", () => {
  els.feedbackModal.classList.add("hidden");
  state.pendingFeedbackMessageId = null;
});

els.fbSubmit.addEventListener("click", async () => {
  if (!state.pendingFeedbackMessageId) return;
  await api(`/api/messages/${state.pendingFeedbackMessageId}/feedback`, {
    method: "POST",
    body: JSON.stringify({
      rating: "down",
      reason: els.fbReason.value,
      comment: els.fbComment.value.trim(),
    }),
  });
  els.feedbackModal.classList.add("hidden");
  state.pendingFeedbackMessageId = null;
  await selectConversation(state.activeConversationId);
});

// Escalations Tab
async function loadEscalations() {
  const data = await api("/api/escalations");
  const list = data.escalations;
  if (list.length === 0) {
    els.escalationsList.innerHTML = `<div class="card muted">No escalated tickets yet. Ask an out-of-scope question or request a human agent to see escalations here.</div>`;
    return;
  }

  els.escalationsList.innerHTML = list
    .map(
      (t) => `
      <div class="card">
        <div class="msg-top">
          <strong>${escapeHtml(t.id)} &bull; ${escapeHtml(t.priority).toUpperCase()} priority</strong>
          <span class="status-tag ${t.status === "open" ? "escalated" : "resolved"}">${escapeHtml(t.status)}</span>
        </div>
        <p style="margin:6px 0;"><strong>Customer Question:</strong> ${escapeHtml(t.customer_question)}</p>
        <p class="muted"><strong>Reason:</strong> ${escapeHtml(t.reason)} (Confidence: ${pct(t.confidence)})</p>
        ${
          t.status === "open"
            ? `<div class="esc-reply-box">
                <textarea rows="3" id="reply-${escapeHtml(t.id)}" placeholder="Write human specialist reply to resolve this ticket and post back into the customer chat..."></textarea>
                <div style="display:flex; gap:8px;">
                  <button class="btn btn-primary btn-sm" data-resolve="${escapeHtml(t.id)}">Send Human Reply &amp; Resolve</button>
                  <button class="btn btn-outline btn-sm" data-open-conv="${escapeHtml(t.conversation_id)}">Open Chat</button>
                </div>
              </div>`
            : `<div style="margin-top:10px; padding:10px; border-radius:8px; background:rgba(34,197,94,0.12); border:1px solid rgba(34,197,94,0.35);">
                <strong>Human Specialist Reply:</strong>
                <div style="margin-top:4px; white-space:pre-wrap;">${escapeHtml(t.agent_reply)}</div>
              </div>`
        }
      </div>`
    )
    .join("");

  els.escalationsList.querySelectorAll("[data-resolve]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.resolve;
      const reply = document.getElementById(`reply-${id}`).value.trim();
      if (!reply) {
        alert("Please enter a human specialist reply.");
        return;
      }
      await api(`/api/escalations/${id}/resolve`, {
        method: "POST",
        body: JSON.stringify({ agent_reply: reply }),
      });
      await loadEscalations();
      await refreshHeaderStats();
      if (state.activeConversationId) {
        await selectConversation(state.activeConversationId);
      }
    });
  });

  els.escalationsList.querySelectorAll("[data-open-conv]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      document.querySelector('[data-tab="chat"]').click();
      await selectConversation(btn.dataset.openConv);
    });
  });
}

els.refreshEscalationsBtn.addEventListener("click", loadEscalations);

// Knowledge Base & Sandbox Tab
async function loadKnowledgeBase() {
  const kb = await api("/api/kb");
  els.kbDocsList.innerHTML = kb.documents
    .map(
      (d) => `
      <div class="kb-doc-row">
        <div style="display:flex; justify-content:space-between; gap:8px;">
          <strong>${escapeHtml(d.doc_title)}</strong>
          <span class="meta-pill">${escapeHtml(d.category)} &bull; ${d.chunk_count} chunks</span>
        </div>
        <div class="muted" style="margin-top:4px;">Sections: ${escapeHtml(d.sections.join(" • "))}</div>
      </div>`
    )
    .join("");
}

els.sandboxForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = els.sandboxQuery.value.trim();
  if (!q) return;
  const data = await api("/api/kb/inspect", {
    method: "POST",
    body: JSON.stringify({ query: q }),
  });
  const a = data.assessment;
  els.sandboxResult.innerHTML = `
    <div class="metric-box">
      <div class="metric-row">
        <strong>Confidence: ${pct(a.confidence)}</strong>
        <span class="conf-badge ${bandClass(a.band)}">${escapeHtml(a.band).toUpperCase()}</span>
      </div>
      <div class="metric-row"><span>Should Escalate?</span><span>${a.should_escalate ? `YES (${escapeHtml(a.escalation_reason)})` : "No"}</span></div>
      ${data.retrieved
        .map(
          (r) => `<div class="chunk-card">
            <h4>${escapeHtml(r.doc_title)} &rsaquo; ${escapeHtml(r.section)}</h4>
            <div class="chunk-scores">
              <span>Combined ${pct(r.combined_score)}</span>
              <span>TF-IDF ${pct(r.tfidf_score)}</span>
              <span>BM25 ${pct(r.bm25_score)}</span>
              <span>Overlap ${pct(r.lexical_overlap)}</span>
            </div>
          </div>`
        )
        .join("")}
    </div>`;
});

els.addDocForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await api("/api/kb/documents", {
    method: "POST",
    body: JSON.stringify({
      category: els.docCategory.value,
      filename: els.docFilename.value,
      content: els.docContent.value,
    }),
  });
  els.addDocStatus.textContent = `Indexed ${res.source_path} (${res.total_chunks} total chunks in KB).`;
  els.docFilename.value = "";
  els.docContent.value = "";
  await loadKnowledgeBase();
  await refreshHeaderStats();
});

// Analytics Tab
async function loadAnalytics() {
  const a = await api("/api/analytics");
  const bands = a.confidence_bands || {};
  els.analyticsKpis.innerHTML = `
    <div class="kpi-card"><div class="muted">Conversations</div><div class="kpi-value">${a.total_conversations}</div></div>
    <div class="kpi-card"><div class="muted">Assistant Replies</div><div class="kpi-value">${a.total_assistant_turns}</div></div>
    <div class="kpi-card"><div class="muted">Avg Confidence</div><div class="kpi-value">${pct(a.average_confidence)}</div></div>
    <div class="kpi-card"><div class="muted">Satisfaction Rate</div><div class="kpi-value">${a.satisfaction_rate_pct !== null ? `${a.satisfaction_rate_pct}%` : "N/A"}</div></div>
    <div class="kpi-card"><div class="muted">Feedback (Up / Down)</div><div class="kpi-value">${a.feedback_up} / ${a.feedback_down}</div></div>
    <div class="kpi-card"><div class="muted">Escalations (Open / Resolved)</div><div class="kpi-value">${a.escalations_open} / ${a.escalations_resolved}</div></div>
    <div class="kpi-card"><div class="muted">Confidence Bands</div><div class="muted" style="margin-top:8px;">High: ${bands.high || 0} &bull; Med: ${bands.medium || 0} &bull; Low: ${bands.low || 0}</div></div>
  `;

  if (a.negative_feedback_items.length === 0) {
    els.negativeFeedbackList.innerHTML = `<div class="muted">No downvoted answers yet.</div>`;
  } else {
    els.negativeFeedbackList.innerHTML = a.negative_feedback_items
      .map(
        (item) => `
        <div class="kb-doc-row">
          <div><strong>Question:</strong> ${escapeHtml(item.user_question || "(unknown)")}</div>
          <div class="muted" style="margin-top:4px;"><strong>Reason:</strong> ${escapeHtml(item.reason || "N/A")} ${item.comment ? `&mdash; ${escapeHtml(item.comment)}` : ""}</div>
          <div class="muted">Confidence: ${pct(item.confidence)} (${escapeHtml(item.confidence_band)})</div>
        </div>`
      )
      .join("");
  }
}

els.refreshAnalyticsBtn.addEventListener("click", loadAnalytics);

// Bootstrap
(async function init() {
  await refreshHeaderStats();
  await loadConversations();
})();
