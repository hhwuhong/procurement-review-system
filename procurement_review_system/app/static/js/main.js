document.addEventListener("DOMContentLoaded", () => {
  const fileInputs = document.querySelectorAll("input[type='file']");
  fileInputs.forEach((input) => {
    input.addEventListener("change", () => {
      if (input.files.length > 0) {
        input.title = `已选择：${input.files[0].name}`;
      }
    });
  });

  initSidebarCollapse();
  initProjectListSelection();
  initProjectListFilters();
  initProjectToolbarTools();
  initConfirmActions();
  initSendRevisionModal();
  initWorkflowPreview();
  initAiStreamForms();
  initAnnotationViewer();
});

function initSidebarCollapse() {
  const appShell = document.querySelector(".app-shell");
  const toggle = document.getElementById("sidebarToggle");
  if (!appShell || !toggle) {
    return;
  }
  const storageKey = "sidebar_collapsed";
  const collapsed = localStorage.getItem(storageKey) === "1";
  appShell.classList.toggle("sidebar-collapsed", collapsed);

  toggle.addEventListener("click", () => {
    const nextCollapsed = !appShell.classList.contains("sidebar-collapsed");
    appShell.classList.toggle("sidebar-collapsed", nextCollapsed);
    localStorage.setItem(storageKey, nextCollapsed ? "1" : "0");
  });
}

function initProjectListSelection() {
  const selectAll = document.getElementById("selectAllProjects");
  const rowCheckboxes = document.querySelectorAll(".project-row-checkbox");
  const bulkForm = document.getElementById("bulkStatusForm");
  if (!selectAll || !rowCheckboxes.length || !bulkForm) {
    return;
  }

  function syncSelectAllState() {
    const checkedCount = Array.from(rowCheckboxes).filter((checkbox) => checkbox.checked).length;
    selectAll.checked = checkedCount > 0 && checkedCount === rowCheckboxes.length;
    selectAll.indeterminate = checkedCount > 0 && checkedCount < rowCheckboxes.length;
  }

  selectAll.addEventListener("change", () => {
    rowCheckboxes.forEach((checkbox) => {
      checkbox.checked = selectAll.checked;
    });
    syncSelectAllState();
  });
  rowCheckboxes.forEach((checkbox) => {
    checkbox.addEventListener("change", syncSelectAllState);
  });

  bulkForm.addEventListener("submit", (event) => {
    const checked = Array.from(rowCheckboxes).filter((checkbox) => checkbox.checked);
    if (!checked.length) {
      event.preventDefault();
      window.alert("请先勾选至少一个项目。");
    }
  });

  syncSelectAllState();
}

function initConfirmActions() {
  const modalElement = document.getElementById("confirmActionModal");
  if (!modalElement || typeof bootstrap === "undefined") {
    return;
  }

  const modal = new bootstrap.Modal(modalElement);
  const titleNode = document.getElementById("confirmActionTitle");
  const messageNode = document.getElementById("confirmActionMessage");
  const confirmButton = document.getElementById("confirmActionSubmit");
  if (!titleNode || !messageNode || !confirmButton) {
    return;
  }

  let pendingForm = null;

  document.querySelectorAll("[data-confirm-submit]").forEach((trigger) => {
    trigger.addEventListener("click", () => {
      const formId = trigger.dataset.confirmSubmit;
      const form = document.getElementById(formId);
      if (!form) {
        return;
      }
      pendingForm = form;
      titleNode.textContent = trigger.dataset.confirmTitle || "确认操作";
      messageNode.textContent = trigger.dataset.confirmMessage || "确认继续执行当前操作吗？";
      confirmButton.className = trigger.dataset.confirmButtonClass || "btn btn-danger";
      confirmButton.textContent = trigger.dataset.confirmButtonText || "确认";
      modal.show();
    });
  });

  confirmButton.addEventListener("click", () => {
    if (!pendingForm) {
      modal.hide();
      return;
    }
    const form = pendingForm;
    pendingForm = null;
    modal.hide();
    form.submit();
  });

  modalElement.addEventListener("hidden.bs.modal", () => {
    pendingForm = null;
  });
}

function initSendRevisionModal() {
  const modalElement = document.getElementById("sendRevisionModal");
  const form = document.getElementById("sendRevisionForm");
  const projectNameInput = document.getElementById("sendRevisionProjectName");
  const purchaserSelect = document.getElementById("sendRevisionPurchaser");
  const nextInput = document.getElementById("sendRevisionNext");
  if (!modalElement || !form || !projectNameInput || !purchaserSelect || !nextInput || typeof bootstrap === "undefined") {
    return;
  }

  const modal = new bootstrap.Modal(modalElement);
  document.querySelectorAll("[data-send-revision-trigger]").forEach((trigger) => {
    trigger.addEventListener("click", () => {
      form.action = trigger.dataset.action || "";
      nextInput.value = trigger.dataset.next || "";
      projectNameInput.value = trigger.dataset.projectName || "";
      purchaserSelect.value = trigger.dataset.currentPurchaserId || "";
      modal.show();
    });
  });
}

function initWorkflowPreview() {
  document.querySelectorAll("[data-workflow-config-scope]").forEach((scope) => {
    const preview = scope.querySelector("[data-workflow-preview]");
    if (!preview) {
      return;
    }
    const roleInputs = scope.querySelectorAll("input[name='enabled_review_roles']");
    const confirmInput = scope.querySelector("input[name='require_admin_final_confirm']");
    const roleNodes = preview.querySelectorAll("[data-workflow-role-node]");
    const emptyRolesNode = preview.querySelector("[data-workflow-empty-roles]");
    const confirmStage = preview.querySelector("[data-workflow-stage='admin_final_confirm']");

    function refresh() {
      const selectedRoles = new Set(
        Array.from(roleInputs)
          .filter((input) => input.checked)
          .map((input) => input.value)
      );

      let visibleRoleCount = 0;
      roleNodes.forEach((node) => {
        const visible = selectedRoles.has(node.dataset.workflowRoleNode);
        node.classList.toggle("d-none", !visible);
        if (visible) {
          visibleRoleCount += 1;
        }
      });
      if (emptyRolesNode) {
        emptyRolesNode.classList.toggle("d-none", visibleRoleCount > 0);
      }
      if (confirmStage && confirmInput) {
        confirmStage.classList.toggle("d-none", !confirmInput.checked);
      }
    }

    roleInputs.forEach((input) => input.addEventListener("change", refresh));
    if (confirmInput) {
      confirmInput.addEventListener("change", refresh);
    }
    refresh();
  });
}

function initProjectListFilters() {
  const panel = document.getElementById("advancedProjectFilters");
  const toggle = document.getElementById("toggleAdvancedFilters");
  if (!panel || !toggle || typeof bootstrap === "undefined") {
    return;
  }

  const storageKey = "project_list_advanced_filters";
  const hasActiveFilters = panel.dataset.activeFilters === "1";
  const collapse = bootstrap.Collapse.getOrCreateInstance(panel, { toggle: false });

  if (hasActiveFilters) {
    collapse.show();
  } else {
    const savedState = localStorage.getItem(storageKey);
    if (savedState === "1") {
      collapse.show();
    } else {
      collapse.hide();
    }
  }

  panel.addEventListener("shown.bs.collapse", () => {
    localStorage.setItem(storageKey, "1");
  });

  panel.addEventListener("hidden.bs.collapse", () => {
    localStorage.setItem(storageKey, "0");
  });
}

function initProjectToolbarTools() {
  const panel = document.getElementById("projectToolbarTools");
  const toggle = document.getElementById("toggleProjectTools");
  if (!panel || !toggle || typeof bootstrap === "undefined") {
    return;
  }

  const storageKey = "project_list_toolbar_tools";
  const collapse = bootstrap.Collapse.getOrCreateInstance(panel, { toggle: false });
  const savedState = localStorage.getItem(storageKey);

  if (savedState === "1") {
    collapse.show();
  } else {
    collapse.hide();
  }

  panel.addEventListener("shown.bs.collapse", () => {
    localStorage.setItem(storageKey, "1");
  });

  panel.addEventListener("hidden.bs.collapse", () => {
    localStorage.setItem(storageKey, "0");
  });
}

function initAnnotationViewer() {
  const payloadNode = document.getElementById("annotationPayload");
  const documentContainer = document.getElementById("annotatedDocument");
  const detailContainer = document.getElementById("annotationDetail");
  const listContainer = document.getElementById("annotationList");
  if (!payloadNode || !documentContainer || !detailContainer || !listContainer) {
    return;
  }

  let annotations = [];
  try {
    annotations = JSON.parse(payloadNode.textContent || "[]");
  } catch (_error) {
    annotations = [];
  }
  if (!annotations.length) {
    return;
  }

  let visibleAnnotations = annotations.slice();
  let currentIndex = 0;

  const toggle = document.getElementById("highlightToggle");
  const filterInputs = document.querySelectorAll("input[name='highlightFilter']");
  const prevBtn = document.getElementById("prevAnnotationBtn");
  const nextBtn = document.getElementById("nextAnnotationBtn");

  function renderDetail(annotation) {
    if (!annotation) {
      detailContainer.classList.add("empty");
      detailContainer.innerHTML = "当前筛选条件下暂无高亮项。";
      return;
    }
    detailContainer.classList.remove("empty");
    const items = annotation.items || [];
    const detailBlocks = items
      .map(
        (item) => `
          <div class="border-top pt-2 mt-2">
            <div><strong>所属维度：</strong>${escapeHtml(item.dimension || "-")}</div>
            <div><strong>对应合规点：</strong>${escapeHtml(item.point_code || "-")} ${escapeHtml(item.point_name || "")}</div>
            <div><strong>问题描述：</strong>${escapeHtml(item.problem || "-")}</div>
            <div><strong>修改建议：</strong>${escapeHtml(item.suggestion || "-")}</div>
          </div>
        `
      )
      .join("");
    detailContainer.innerHTML = `
      <div><strong>命中文本：</strong>${escapeHtml(annotation.display_text || "-")}</div>
      <div><strong>段落序号：</strong>${annotation.paragraph_index || "-"}</div>
      <div><strong>页码：</strong>${annotation.page_no || "-"}</div>
      ${detailBlocks}
    `;
  }

  function setActive(annotationId) {
    document.querySelectorAll(".risk-highlight, .risk-panel-item").forEach((node) => {
      node.classList.remove("is-active");
    });
    const highlightNode = document.getElementById(annotationId);
    const listNode = listContainer.querySelector(`[data-annotation-target='${annotationId}']`);
    if (highlightNode) {
      highlightNode.classList.add("is-active");
      highlightNode.scrollIntoView({ behavior: "smooth", block: "center" });
    }
    if (listNode) {
      listNode.classList.add("is-active");
      listNode.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    const annotation = visibleAnnotations.find((item) => item.id === annotationId);
    renderDetail(annotation);
  }

  function refreshVisibility() {
    const selectedFilter = document.querySelector("input[name='highlightFilter']:checked")?.value || "全部";
    visibleAnnotations = annotations.filter((item) => selectedFilter === "全部" || item.dimension === selectedFilter);

    document.querySelectorAll(".risk-highlight").forEach((node) => {
      const annotation = annotations.find((item) => item.id === node.dataset.annotationId);
      const visible = annotation && (selectedFilter === "全部" || annotation.dimension === selectedFilter);
      node.classList.toggle("filtered-out", !visible);
    });

    listContainer.querySelectorAll(".risk-panel-item").forEach((node) => {
      const visible = selectedFilter === "全部" || node.dataset.dimension === selectedFilter;
      node.style.display = visible ? "" : "none";
    });

    const hashAnnotationId = window.location.hash ? decodeURIComponent(window.location.hash.slice(1)) : "";
    const hashIndex = visibleAnnotations.findIndex((item) => item.id === hashAnnotationId);
    currentIndex = hashIndex >= 0 ? hashIndex : 0;
    if (visibleAnnotations.length) {
      setActive(visibleAnnotations[currentIndex].id);
    } else {
      renderDetail(null);
    }
  }

  filterInputs.forEach((input) => input.addEventListener("change", refreshVisibility));
  listContainer.querySelectorAll(".risk-panel-item").forEach((button) => {
    button.addEventListener("click", () => {
      const id = button.dataset.annotationTarget;
      currentIndex = Math.max(visibleAnnotations.findIndex((item) => item.id === id), 0);
      setActive(id);
    });
  });
  document.querySelectorAll(".risk-highlight").forEach((highlight) => {
    highlight.addEventListener("click", () => {
      if (highlight.classList.contains("filtered-out")) {
        return;
      }
      const id = highlight.dataset.annotationId;
      currentIndex = Math.max(visibleAnnotations.findIndex((item) => item.id === id), 0);
      setActive(id);
    });
  });

  if (toggle) {
    toggle.addEventListener("change", () => {
      documentContainer.classList.toggle("document-highlights-off", !toggle.checked);
    });
  }
  if (prevBtn) {
    prevBtn.addEventListener("click", () => {
      if (!visibleAnnotations.length) return;
      currentIndex = (currentIndex - 1 + visibleAnnotations.length) % visibleAnnotations.length;
      setActive(visibleAnnotations[currentIndex].id);
    });
  }
  if (nextBtn) {
    nextBtn.addEventListener("click", () => {
      if (!visibleAnnotations.length) return;
      currentIndex = (currentIndex + 1) % visibleAnnotations.length;
      setActive(visibleAnnotations[currentIndex].id);
    });
  }

  refreshVisibility();
}

function initAiStreamForms() {
  const forms = document.querySelectorAll("form[data-ai-stream-form]");
  const modalElement = document.getElementById("aiStreamModal");
  if (!forms.length || !modalElement || typeof bootstrap === "undefined" || typeof window.fetch !== "function") {
    return;
  }

  const modal = new bootstrap.Modal(modalElement, {
    backdrop: "static",
    keyboard: false,
  });
  const titleNode = document.getElementById("aiStreamModalTitle");
  const statusNode = document.getElementById("aiStreamModalStatus");
  const progressNode = document.getElementById("aiStreamProgressLog");
  const outputNode = document.getElementById("aiStreamOutput");
  const closeButton = document.getElementById("aiStreamModalClose");
  const dismissButton = document.getElementById("aiStreamDismissButton");
  const resultLink = document.getElementById("aiStreamResultLink");
  const footerHint = document.getElementById("aiStreamFooterHint");
  if (!titleNode || !statusNode || !progressNode || !outputNode || !closeButton || !dismissButton || !resultLink || !footerHint) {
    return;
  }

  let activeController = null;
  let shouldReloadAfterClose = false;
  let completedRedirectUrl = "";
  let completedReloadUrl = "";

  function setClosable(enabled) {
    closeButton.disabled = !enabled;
    dismissButton.disabled = !enabled;
  }

  function appendProgress(message, stateClass = "") {
    const item = document.createElement("div");
    item.className = `ai-stream-log-item ${stateClass}`.trim();
    item.innerHTML = `
      <div class="small text-muted mb-1">${new Date().toLocaleTimeString("zh-CN", { hour12: false })}</div>
      <div>${escapeHtml(message || "-")}</div>
    `;
    progressNode.appendChild(item);
    progressNode.scrollTop = progressNode.scrollHeight;
  }

  function appendOutput(text) {
    outputNode.textContent += text;
    outputNode.scrollTop = outputNode.scrollHeight;
  }

  function resetModal(form) {
    titleNode.textContent = form.dataset.aiStreamTitle || "AI 大模型执行中";
    statusNode.textContent = "正在提交请求…";
    progressNode.innerHTML = "";
    outputNode.textContent = "";
    resultLink.classList.add("d-none");
    resultLink.removeAttribute("href");
    footerHint.textContent = "执行中请勿关闭页面。";
    completedRedirectUrl = "";
    completedReloadUrl = "";
    shouldReloadAfterClose = false;
    setClosable(false);
  }

  async function consumeEventStream(response) {
    if (!response.ok || !response.body) {
      const errorText = await response.text();
      throw new Error(errorText || `请求失败，HTTP ${response.status}`);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
      let boundaryIndex = buffer.indexOf("\n\n");
      while (boundaryIndex >= 0) {
        const rawEvent = buffer.slice(0, boundaryIndex);
        buffer = buffer.slice(boundaryIndex + 2);
        handleServerEvent(rawEvent);
        boundaryIndex = buffer.indexOf("\n\n");
      }
      if (done) {
        if (buffer.trim()) {
          handleServerEvent(buffer);
        }
        break;
      }
    }
  }

  function handleServerEvent(rawEvent) {
    const lines = rawEvent
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    if (!lines.length) {
      return;
    }
    let eventType = "message";
    const dataLines = [];
    lines.forEach((line) => {
      if (line.startsWith("event:")) {
        eventType = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    });
    if (!dataLines.length) {
      return;
    }

    let payload = {};
    try {
      payload = JSON.parse(dataLines.join("\n"));
    } catch (_error) {
      payload = { message: dataLines.join("\n") };
    }

    if (eventType === "delta") {
      statusNode.textContent = "大模型正在返回内容…";
      appendOutput(payload.message || "");
      return;
    }

    if (eventType === "status") {
      statusNode.textContent = payload.message || "正在执行…";
      appendProgress(payload.message || "正在执行…");
      return;
    }

    if (eventType === "completed") {
      statusNode.textContent = payload.message || "执行完成";
      appendProgress(payload.message || "执行完成", "is-completed");
      completedRedirectUrl = payload.redirect_url || "";
      completedReloadUrl = payload.reload_url || "";
      if (completedRedirectUrl) {
        resultLink.href = completedRedirectUrl;
        resultLink.classList.remove("d-none");
      }
      footerHint.textContent = "执行完成，可关闭弹窗或直接查看结果。";
      shouldReloadAfterClose = true;
      setClosable(true);
      return;
    }

    if (eventType === "error") {
      statusNode.textContent = payload.message || "执行失败";
      appendProgress(payload.message || "执行失败", "is-error");
      footerHint.textContent = "执行失败，可关闭弹窗后重新发起。";
      setClosable(true);
    }
  }

  forms.forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const streamUrl = form.dataset.aiStreamAction;
      if (!streamUrl) {
        form.submit();
        return;
      }

      resetModal(form);
      appendProgress("请求已发出，等待服务端响应。");
      modal.show();
      activeController = new AbortController();

      try {
        const response = await fetch(streamUrl, {
          method: "POST",
          body: new FormData(form),
          headers: {
            Accept: "text/event-stream",
            "X-Requested-With": "XMLHttpRequest",
          },
          signal: activeController.signal,
        });
        await consumeEventStream(response);
      } catch (error) {
        if (error.name === "AbortError") {
          return;
        }
        statusNode.textContent = "执行失败";
        appendProgress(error.message || "流式请求失败。", "is-error");
        footerHint.textContent = "执行失败，可关闭弹窗后重新发起。";
        setClosable(true);
      } finally {
        activeController = null;
      }
    });
  });

  modalElement.addEventListener("hidden.bs.modal", () => {
    if (activeController) {
      activeController.abort();
      activeController = null;
    }
    if (shouldReloadAfterClose) {
      window.location.href = completedRedirectUrl || completedReloadUrl || window.location.href;
    }
  });
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
