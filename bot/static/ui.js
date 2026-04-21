document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("[data-order-form]");
  if (!form) {
    return;
  }

  const typeInputs = Array.from(form.querySelectorAll('input[name="order_type"]'));
  const priceField = form.querySelector('[data-field-role="price"]');
  const stopPriceField = form.querySelector('[data-field-role="stop-price"]');
  const priceInput = form.querySelector('input[name="price"]');
  const stopPriceInput = form.querySelector('input[name="stop_price"]');
  const resultPanel = document.querySelector("[data-result-panel]");
  const previewFields = document.querySelectorAll("[data-preview-field]");
  const confirmShell = document.querySelector("[data-confirm-shell]");
  const confirmSummary = document.querySelector("[data-confirm-summary]");
  const confirmApprove = document.querySelector("[data-confirm-approve]");
  const confirmCloseButtons = document.querySelectorAll("[data-confirm-close]");
  const actionButtons = Array.from(form.querySelectorAll('button[name="action"]'));

  let pendingAction = null;

  const updateConditionalFields = () => {
    const selected = getSelectedOrderType(typeInputs);
    const needsPrice = selected === "LIMIT" || selected === "STOP_LIMIT";
    const needsStopPrice = selected === "STOP_LIMIT";

    toggleField(priceField, priceInput, needsPrice, "70000.1");
    toggleField(stopPriceField, stopPriceInput, needsStopPrice, "69950.0");
    updateLivePreview(previewFields, form, selected);
  };

  typeInputs.forEach((input) => {
    input.addEventListener("change", updateConditionalFields);
  });

  form.querySelectorAll("input, select").forEach((field) => {
    field.addEventListener("input", () => updateLivePreview(previewFields, form, getSelectedOrderType(typeInputs)));
    field.addEventListener("change", () => updateLivePreview(previewFields, form, getSelectedOrderType(typeInputs)));
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submitter = event.submitter;
    const action = submitter?.value || "validate";

    if (action === "submit") {
      pendingAction = action;
      openConfirmation(confirmShell, confirmSummary, collectPreviewState(form, getSelectedOrderType(typeInputs)));
      return;
    }

    await executeAction(action);
  });

  confirmCloseButtons.forEach((button) => {
    button.addEventListener("click", () => closeConfirmation(confirmShell));
  });

  if (confirmApprove) {
    confirmApprove.addEventListener("click", async () => {
      closeConfirmation(confirmShell);
      await executeAction(pendingAction || "submit");
      pendingAction = null;
    });
  }

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeConfirmation(confirmShell);
    }
  });

  updateConditionalFields();

  async function executeAction(action) {
    const apiUrl = form.dataset.apiUrl;
    if (!apiUrl || !resultPanel) {
      return;
    }

    const formData = new FormData(form);
    formData.set("action", action);

    setBusyState(resultPanel, actionButtons, action);
    renderPendingState(resultPanel, action);

    try {
      const response = await fetch(apiUrl, {
        method: "POST",
        body: formData,
        headers: {
          "X-Requested-With": "fetch",
        },
      });

      const payload = await response.json();
      renderResultPanel(resultPanel, payload);
      updateLivePreview(previewFields, form, getSelectedOrderType(typeInputs));
      resultPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (error) {
      renderNetworkError(resultPanel);
    } finally {
      clearBusyState(resultPanel, actionButtons);
    }
  }
});

function getSelectedOrderType(typeInputs) {
  return typeInputs.find((input) => input.checked)?.value || "MARKET";
}

function toggleField(fieldWrapper, input, shouldShow, placeholder) {
  if (!fieldWrapper || !input) {
    return;
  }

  fieldWrapper.classList.toggle("is-hidden", !shouldShow);
  input.required = shouldShow;
  input.placeholder = shouldShow ? placeholder : "";
  if (!shouldShow) {
    input.value = "";
  }
}

function collectPreviewState(form, selectedOrderType) {
  const formData = new FormData(form);
  const price = formData.get("price")?.toString().trim();
  const stopPrice = formData.get("stop_price")?.toString().trim();

  return {
    symbol: formData.get("symbol")?.toString().trim().toUpperCase() || "BTCUSDT",
    side: formData.get("side")?.toString().trim().toUpperCase() || "BUY",
    order_type: selectedOrderType.replaceAll("_", "-"),
    quantity: formData.get("quantity")?.toString().trim() || "0.001",
    price: price || "Not needed",
    stop_price: stopPrice || "Not needed",
  };
}

function updateLivePreview(previewFields, form, selectedOrderType) {
  const previewState = collectPreviewState(form, selectedOrderType);
  previewFields.forEach((node) => {
    const key = node.dataset.previewField;
    if (!key) {
      return;
    }
    node.textContent = previewState[key] || "Not needed";
  });
}

function openConfirmation(confirmShell, confirmSummary, previewState) {
  if (!confirmShell || !confirmSummary) {
    return;
  }
  confirmSummary.innerHTML = Object.entries(previewState)
    .map(
      ([key, value]) => `
        <div class="confirm-card">
          <span>${escapeHtml(key.replaceAll("_", " "))}</span>
          <strong>${escapeHtml(value)}</strong>
        </div>
      `
    )
    .join("");
  confirmShell.hidden = false;
}

function closeConfirmation(confirmShell) {
  if (confirmShell) {
    confirmShell.hidden = true;
  }
}

function setBusyState(resultPanel, actionButtons, action) {
  resultPanel?.classList.add("is-busy");
  actionButtons.forEach((button) => {
    button.disabled = true;
    if (button.value === action) {
      button.dataset.originalText = button.textContent;
      button.textContent = action === "submit" ? "Sending..." : "Validating...";
    }
  });
}

function clearBusyState(resultPanel, actionButtons) {
  resultPanel?.classList.remove("is-busy");
  actionButtons.forEach((button) => {
    button.disabled = false;
    if (button.dataset.originalText) {
      button.textContent = button.dataset.originalText;
      delete button.dataset.originalText;
    }
  });
}

function renderPendingState(resultPanel, action) {
  if (!resultPanel) {
    return;
  }

  resultPanel.innerHTML = `
    <div class="status-block neutral">
      <p class="status-label">${action === "submit" ? "Sending" : "Validating"}</p>
      <p class="status-text">
        ${action === "submit"
          ? "Submitting the order to Binance Futures Testnet and waiting for a response."
          : "Running validation, exchange-rule checks, and preparing the request preview."}
      </p>
    </div>
  `;
}

function renderResultPanel(resultPanel, payload) {
  if (!resultPanel) {
    return;
  }

  const error = payload?.error;
  const result = payload?.result;

  if (error) {
    resultPanel.innerHTML = `
      <div class="status-block error">
        <p class="status-label">${escapeHtml(error.kind || "Error")}</p>
        <p class="status-text">${escapeHtml(error.message || "Unknown error.")}</p>
        ${error.log_file ? `<p class="logline">Log file: ${escapeHtml(error.log_file)}</p>` : ""}
      </div>
    `;
    return;
  }

  if (!result) {
    resultPanel.innerHTML = `
      <div class="status-block neutral">
        <p class="status-label">Ready</p>
        <p class="status-text">No response was returned from the server.</p>
      </div>
    `;
    return;
  }

  const summary = Object.entries(result.summary || {})
    .map(
      ([key, value]) => `
        <div class="datum">
          <span class="datum-label">${escapeHtml(key.replaceAll("_", " "))}</span>
          <strong>${escapeHtml(value)}</strong>
        </div>
      `
    )
    .join("");

  const warnings = (result.warnings || []).length
    ? `
      <div class="notes">
        <p class="notes-title">Warnings</p>
        <ul>
          ${(result.warnings || []).map((warning) => `<li>${escapeHtml(warning)}</li>`).join("")}
        </ul>
      </div>
    `
    : "";

  const requestPayload = result.request_payload
    ? `
      <div class="payload-panel">
        <p class="notes-title">Sanitized request payload</p>
        <pre>${escapeHtml(result.request_payload)}</pre>
      </div>
    `
    : "";

  const response = result.response
    ? `
      <div class="response-grid">
        ${Object.entries(result.response)
          .filter(([, value]) => Boolean(value))
          .map(
            ([key, value]) => `
              <div class="response-item">
                <span>${escapeHtml(key.replaceAll("_", " "))}</span>
                <strong>${escapeHtml(value)}</strong>
              </div>
            `
          )
          .join("")}
      </div>
    `
    : "";

  resultPanel.innerHTML = `
    <div class="status-block success">
      <p class="status-label">${escapeHtml(result.mode)}</p>
      <p class="status-text">
        ${result.request_payload
          ? "Local validation completed. No exchange order was sent."
          : "Binance Futures Testnet accepted the order request."}
      </p>
    </div>

    <div class="data-strip">${summary}</div>
    ${warnings}
    ${requestPayload}
    ${response}
    <p class="logline">Log file: ${escapeHtml(result.log_file || "")}</p>
  `;
}

function renderNetworkError(resultPanel) {
  if (!resultPanel) {
    return;
  }

  resultPanel.innerHTML = `
    <div class="status-block error">
      <p class="status-label">Network error</p>
      <p class="status-text">The local UI could not reach the Flask endpoint. Check that the server is still running and try again.</p>
    </div>
  `;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}
