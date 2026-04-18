document.addEventListener("DOMContentLoaded", () => {
  const fileInputs = document.querySelectorAll("input[type='file']");
  fileInputs.forEach((input) => {
    input.addEventListener("change", () => {
      if (input.files.length > 0) {
        input.title = `已选择：${input.files[0].name}`;
      }
    });
  });

  initAnnotationViewer();
});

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
            <div><strong>风险等级：</strong>${escapeHtml(item.risk_level || "-")}</div>
            <div><strong>问题描述：</strong>${escapeHtml(item.problem || "-")}</div>
            <div><strong>依据说明：</strong>${escapeHtml(item.basis || "-")}</div>
            <div><strong>修改建议：</strong>${escapeHtml(item.suggestion || "-")}</div>
            <div><strong>是否必须整改：</strong>${item.required_fix ? "是" : "否"}</div>
            <div><strong>置信度：</strong>${Number(item.confidence || 0).toFixed(2)}</div>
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

    currentIndex = 0;
    if (visibleAnnotations.length) {
      setActive(visibleAnnotations[0].id);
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

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
