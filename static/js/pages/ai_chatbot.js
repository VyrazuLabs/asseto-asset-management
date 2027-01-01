/* =============================================================================
   ai_chatbot.js — VS Code-style AI chat panel UI logic (Step 1: frontend input)
   Sends user messages to the chatbot endpoint and renders the response.
   Conversation state lives only in browser sessionStorage (no DB storage).
   ============================================================================= */

(function () {
  'use strict';

  const STORAGE_MESSAGES_KEY = 'aiChatMessages';
  const STORAGE_OPEN_KEY = 'aiChatOpen';
  const STORAGE_WIDTH_KEY = 'aiChatWidth';
  const MAX_STORED_MESSAGES = 100;
  const MIN_WIDTH = 340;
  const MAX_WIDTH = 760;

  function init() {
    const toggleBtn = document.getElementById('aiChatToggle');
    const panel = document.getElementById('aiChatPanel');
    const closeBtn = document.getElementById('aiChatCloseBtn');
    const newBtn = document.getElementById('aiChatNewBtn');
    const messagesEl = document.getElementById('aiChatMessages');
    const resizeHandle = document.getElementById('aiChatResizeHandle');
    const form = document.getElementById('aiChatForm');
    const input = document.getElementById('aiChatInput');
    const sendBtn = document.getElementById('aiChatSendBtn');

    if (!toggleBtn || !panel || !form || !input || !messagesEl) return;

    const url = form.getAttribute('action');
    const welcomeNode = messagesEl.querySelector('.ai-chat-welcome');
    const welcomeTemplate = welcomeNode ? welcomeNode.cloneNode(true) : null;

    let messages = loadMessages();
    let pendingCount = 0;
    let typingEl = null;
    let conversationId = 0;

    // ── Storage helpers ─────────────────────────────────────────────────────

    function loadMessages() {
      try {
        const raw = sessionStorage.getItem(STORAGE_MESSAGES_KEY);
        const parsed = raw ? JSON.parse(raw) : [];
        return Array.isArray(parsed) ? parsed : [];
      } catch (err) {
        return [];
      }
    }

    function saveMessages() {
      try {
        const trimmed = messages.slice(-MAX_STORED_MESSAGES);
        sessionStorage.setItem(STORAGE_MESSAGES_KEY, JSON.stringify(trimmed));
      } catch (err) {
        /* sessionStorage unavailable or full — chat still works in memory */
      }
    }

    function getCSRFToken() {
      const field = form.querySelector('[name="csrfmiddlewaretoken"]');
      if (field && field.value) return field.value;

      const cookies = document.cookie ? document.cookie.split(';') : [];
      for (const cookie of cookies) {
        const trimmed = cookie.trim();
        if (trimmed.indexOf('csrftoken=') === 0) {
          return decodeURIComponent(trimmed.substring('csrftoken='.length));
        }
      }
      return '';
    }

    // ── Panel open / close ──────────────────────────────────────────────────

    function isOpen() {
      return panel.classList.contains('ai-chat-open');
    }

    function openPanel(restoreFocus) {
      panel.classList.add('ai-chat-open');
      panel.setAttribute('aria-hidden', 'false');
      toggleBtn.setAttribute('aria-expanded', 'true');
      toggleBtn.classList.add('ai-chat-active');
      try {
        sessionStorage.setItem(STORAGE_OPEN_KEY, '1');
      } catch (err) {
        /* ignore storage errors */
      }
      scrollToBottom();
      window.setTimeout(function () {
        input.focus({ preventScroll: true });
      }, restoreFocus ? 0 : 120);
    }

    function closePanel() {
      const hadFocus = panel.contains(document.activeElement);
      panel.classList.remove('ai-chat-open');
      panel.setAttribute('aria-hidden', 'true');
      toggleBtn.setAttribute('aria-expanded', 'false');
      toggleBtn.classList.remove('ai-chat-active');
      try {
        sessionStorage.setItem(STORAGE_OPEN_KEY, '0');
      } catch (err) {
        /* ignore storage errors */
      }
      if (hadFocus) toggleBtn.focus({ preventScroll: true });
    }

    toggleBtn.addEventListener('click', function () {
      if (isOpen()) {
        closePanel();
      } else {
        openPanel(false);
      }
    });

    if (closeBtn) closeBtn.addEventListener('click', closePanel);

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && isOpen()) {
        if (document.querySelector('.modal.show, .offcanvas.show')) return;
        closePanel();
        return;
      }

      if (
        (event.ctrlKey || event.metaKey) &&
        event.shiftKey &&
        event.key.toLowerCase() === 'a'
      ) {
        event.preventDefault();
        if (isOpen()) {
          closePanel();
        } else {
          openPanel(false);
        }
      }
    });

    // ── Message rendering (XSS-safe: uses textContent for all message text) ──

    function scrollToBottom() {
      messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function buildActionNode(action) {
      if (!action || action.type !== 'link' || !action.url || !action.label) return null;
      const link = document.createElement('a');
      link.className = 'ai-chat-action-link';
      link.href = action.url;
      link.textContent = action.label;
      link.setAttribute('role', 'button');
      return link;
    }

    function buildBubbleNode(item) {
      const row = document.createElement('div');
      row.className = 'ai-chat-message';
      if (item.role === 'user') row.classList.add('ai-chat-from-user');
      if (item.role === 'error') row.classList.add('ai-chat-is-error');

      const wrap = document.createElement('div');
      wrap.className = 'ai-chat-bubble-wrap';

      const bubble = document.createElement('div');
      bubble.className = 'ai-chat-bubble';
      bubble.textContent = item.text;

      wrap.appendChild(bubble);

      if (Array.isArray(item.actions) && item.actions.length) {
        const actions = document.createElement('div');
        actions.className = 'ai-chat-actions';
        item.actions.forEach(function (action) {
          const node = buildActionNode(action);
          if (node) actions.appendChild(node);
        });
        if (actions.childNodes.length) wrap.appendChild(actions);
      }

      const time = document.createElement('span');
      time.className = 'ai-chat-msg-time';
      time.textContent = item.time || '';

      wrap.appendChild(time);

      if (item.role !== 'user') {
        const avatar = document.createElement('div');
        avatar.className = 'ai-chat-msg-avatar';
        avatar.setAttribute('aria-hidden', 'true');
        const icon = document.createElement('i');
        icon.className = 'bi bi-stars';
        avatar.appendChild(icon);
        row.appendChild(avatar);
      }

      row.appendChild(wrap);
      return row;
    }

    function renderAllMessages() {
      messagesEl.innerHTML = '';
      if (!messages.length) {
        if (welcomeTemplate) messagesEl.appendChild(welcomeTemplate.cloneNode(true));
        return;
      }
      const fragment = document.createDocumentFragment();
      messages.forEach(function (item) {
        fragment.appendChild(buildBubbleNode(item));
      });
      messagesEl.appendChild(fragment);
      scrollToBottom();
    }

    function pushMessage(item) {
      const welcome = messagesEl.querySelector('.ai-chat-welcome');
      if (welcome) welcome.remove();

      messages.push(item);
      saveMessages();
      messagesEl.appendChild(buildBubbleNode(item));
      scrollToBottom();
    }

    function showTypingIndicator() {
      pendingCount += 1;
      if (typingEl) return;

      typingEl = document.createElement('div');
      typingEl.className = 'ai-chat-message ai-chat-from-bot';
      typingEl.id = 'aiChatTypingIndicator';

      const avatar = document.createElement('div');
      avatar.className = 'ai-chat-msg-avatar';
      avatar.setAttribute('aria-hidden', 'true');
      const icon = document.createElement('i');
      icon.className = 'bi bi-stars';
      avatar.appendChild(icon);

      const bubble = document.createElement('div');
      bubble.className = 'ai-chat-bubble ai-chat-typing';
      bubble.setAttribute('aria-label', 'Asseto chat-bot is typing');
      for (let i = 0; i < 3; i += 1) {
        const dot = document.createElement('span');
        dot.className = 'ai-chat-typing-dot';
        bubble.appendChild(dot);
      }

      typingEl.appendChild(avatar);
      typingEl.appendChild(bubble);
      messagesEl.appendChild(typingEl);
      scrollToBottom();
    }

    function hideTypingIndicator() {
      pendingCount = Math.max(0, pendingCount - 1);
      if (pendingCount === 0 && typingEl) {
        typingEl.remove();
        typingEl = null;
      }
    }

    // ── Sending messages ────────────────────────────────────────────────────

    function nowTime() {
      return new Date().toLocaleTimeString([], {
        hour: '2-digit',
        minute: '2-digit',
      });
    }

    async function sendMessage(text) {
      const clean = (text || '').trim();
      if (!clean) return;

      const currentConversation = conversationId;
      pushMessage({ role: 'user', text: clean, time: nowTime() });

      if (input.value.trim() === clean) {
        input.value = '';
        autoResizeInput();
        updateSendButton();
      }

      showTypingIndicator();

      try {
        const response = await fetch(url, {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCSRFToken(),
            'X-Requested-With': 'XMLHttpRequest',
          },
          body: JSON.stringify({ message: clean }),
        });

        const data = await response.json().catch(function () {
          return null;
        });

        if (currentConversation !== conversationId) return;
        hideTypingIndicator();

        if (response.ok && data && data.success) {
          pushMessage({
            role: 'bot',
            text: data.reply || data.message || '',
            time: nowTime(),
            actions: Array.isArray(data.ui_actions) ? data.ui_actions : [],
          });
        } else {
          const errText =
            data && data.error
              ? data.error
              : 'Sorry, something went wrong. Please try again.';
          pushMessage({ role: 'error', text: errText, time: nowTime() });
        }
      } catch (err) {
        if (currentConversation !== conversationId) return;
        hideTypingIndicator();
        pushMessage({
          role: 'error',
          text: 'Could not reach the server. Please check your connection and try again.',
          time: nowTime(),
        });
      }
    }

    form.addEventListener('submit', function (event) {
      event.preventDefault();
      sendMessage(input.value);
    });

    input.addEventListener('input', function () {
      autoResizeInput();
      updateSendButton();
    });

    input.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        if (input.value.trim()) sendMessage(input.value);
      }
    });

    function autoResizeInput() {
      input.style.height = 'auto';
      input.style.height = Math.min(input.scrollHeight, 140) + 'px';
    }

    function updateSendButton() {
      if (sendBtn) sendBtn.disabled = !input.value.trim();
    }

    // Suggestion chips (event delegation so re-rendered welcome keeps working)
    messagesEl.addEventListener('click', function (event) {
      const chip = event.target.closest('.ai-chat-suggestion');
      if (!chip) return;
      const prompt = chip.getAttribute('data-prompt') || chip.textContent;
      sendMessage(prompt);
    });

    // New conversation button
    if (newBtn) {
      newBtn.addEventListener('click', function () {
        conversationId += 1;
        messages = [];
        pendingCount = 0;
        if (typingEl) {
          typingEl.remove();
          typingEl = null;
        }
        saveMessages();
        renderAllMessages();
        input.value = '';
        autoResizeInput();
        updateSendButton();
        input.focus({ preventScroll: true });
      });
    }

    // ── Drag-to-resize left edge (IDE sidebar style) ────────────────────────

    function clampWidth(width) {
      const maxAllowed = Math.min(MAX_WIDTH, window.innerWidth - 24);
      return Math.max(MIN_WIDTH, Math.min(maxAllowed, width));
    }

    function applySavedWidth() {
      try {
        const saved = parseInt(localStorage.getItem(STORAGE_WIDTH_KEY), 10);
        if (saved && window.innerWidth > 575) {
          panel.style.width = clampWidth(saved) + 'px';
        }
      } catch (err) {
        /* ignore storage errors */
      }
    }

    if (resizeHandle) {
      resizeHandle.addEventListener('pointerdown', function (event) {
        if (window.innerWidth <= 575) return;
        event.preventDefault();
        resizeHandle.setPointerCapture(event.pointerId);
        panel.classList.add('ai-chat-resizing');
        document.body.classList.add('ai-chat-resizing');
      });

      resizeHandle.addEventListener('pointermove', function (event) {
        if (!panel.classList.contains('ai-chat-resizing')) return;
        const width = clampWidth(window.innerWidth - event.clientX - 12);
        panel.style.width = width + 'px';
      });

      function endResize(event) {
        if (!panel.classList.contains('ai-chat-resizing')) return;
        panel.classList.remove('ai-chat-resizing');
        document.body.classList.remove('ai-chat-resizing');
        if (resizeHandle.hasPointerCapture(event.pointerId)) {
          resizeHandle.releasePointerCapture(event.pointerId);
        }
        try {
          localStorage.setItem(
            STORAGE_WIDTH_KEY,
            String(parseInt(panel.style.width, 10) || 400)
          );
        } catch (err) {
          /* ignore storage errors */
        }
      }

      resizeHandle.addEventListener('pointerup', endResize);
      resizeHandle.addEventListener('pointercancel', endResize);
    }

    window.addEventListener('resize', function () {
      if (window.innerWidth > 575 && panel.style.width) {
        panel.style.width = clampWidth(parseInt(panel.style.width, 10) || 400) + 'px';
      }
    });

    // ── Initial state ───────────────────────────────────────────────────────

    applySavedWidth();
    renderAllMessages();
    autoResizeInput();
    updateSendButton();

    let shouldRestoreOpen = false;
    try {
      shouldRestoreOpen = sessionStorage.getItem(STORAGE_OPEN_KEY) === '1';
    } catch (err) {
      shouldRestoreOpen = false;
    }

    if (shouldRestoreOpen) {
      panel.classList.add('ai-chat-no-transition');
      openPanel(true);
      window.requestAnimationFrame(function () {
        window.requestAnimationFrame(function () {
          panel.classList.remove('ai-chat-no-transition');
        });
      });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
