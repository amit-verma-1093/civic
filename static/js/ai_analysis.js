/**
 * CivicSignal AI - Interactive Gemini AI Complaint Analysis Agent UI.
 * Calls POST /api/ai/analyze (CSRF-protected), displays editable structured output,
 * tool-call execution trace, and related-complaint warnings.
 * IMPORTANT: Never auto-submits or routes a complaint without user/admin approval.
 */
document.addEventListener("DOMContentLoaded", () => {
  const analyzeBtn = document.getElementById("btnAnalyzeAI");
  const reanalyzeBtn = document.getElementById("btnReanalyzeAI");
  const approveBtn = document.getElementById("btnApproveAI");
  const editToggleBtn = document.getElementById("btnEditAI");
  const panel = document.getElementById("aiResultPanel");
  const spinner = document.getElementById("aiLoadingState");
  const errorBox = document.getElementById("aiErrorBox");
  const reportForm = document.getElementById("complaintReportForm");

  if (!analyzeBtn || !panel) return;

  let latestAnalysis = null;

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text == null ? "" : String(text);
    return div.innerHTML;
  }

  function renderAnalysis(data) {
    latestAnalysis = data;
    panel.classList.remove("d-none");

    // Provider badge (honest Gemini vs Rule-Based Fallback label)
    const badgeEl = document.getElementById("aiProviderBadge");
    if (badgeEl) {
      badgeEl.className = data.is_fallback ? "ai-pill ai-pill-fallback" : "ai-pill ai-pill-live";
      badgeEl.innerHTML = data.is_fallback
        ? `<i class="bi bi-info-circle"></i> ${escapeHtml(data.analysis_provider)}`
        : `<i class="bi bi-stars"></i> ${escapeHtml(data.analysis_provider)}`;
    }

    const noticeEl = document.getElementById("aiFallbackNotice");
    if (noticeEl) {
      if (data.fallback_reason) {
        noticeEl.textContent = data.fallback_reason;
        noticeEl.classList.remove("d-none");
      } else {
        noticeEl.classList.add("d-none");
      }
    }

    // Editable fields inside the AI review card
    document.getElementById("aiFieldProblem").value = data.identified_problem || "";
    document.getElementById("aiFieldTitle").value = data.normalized_title || "";
    document.getElementById("aiFieldCategory").value = data.category || "Other";
    document.getElementById("aiFieldStructuredDesc").value = data.structured_description || "";
    document.getElementById("aiFieldPriority").value = data.priority || "Medium";
    document.getElementById("aiFieldDepartment").value = data.department || "";
    document.getElementById("aiReasonText").textContent = data.recommendation_reason || "";
    document.getElementById("aiConfidenceText").textContent = `${Math.round((data.confidence || 0.75) * 100)}%`;

    const locText = data.extracted_location || "No specific location detected in description";
    document.getElementById("aiExtractedLocation").textContent = locText;

    // Safety indicators chips
    const safetyWrap = document.getElementById("aiSafetyIndicators");
    safetyWrap.innerHTML = (data.safety_indicators || [])
      .map((s) => `<span class="badge bg-danger-subtle text-danger border border-danger-subtle me-1 mb-1">${escapeHtml(s)}</span>`)
      .join("");

    // Missing info list
    const missingWrap = document.getElementById("aiMissingInfo");
    if ((data.missing_information || []).length === 0) {
      missingWrap.innerHTML = `<li class="text-success">No major missing details detected.</li>`;
    } else {
      missingWrap.innerHTML = data.missing_information
        .map((m) => `<li>${escapeHtml(m)}</li>`)
        .join("");
    }

    // Tool execution trace
    const traceWrap = document.getElementById("aiToolTrace");
    traceWrap.innerHTML = (data.tool_trace || [])
      .map(
        (step) => `
        <div class="cs-tool-step">
          <span class="cs-tool-num">${escapeHtml(step.step)}</span>
          <div class="flex-grow-1">
            <div class="fw-semibold text-navy"><code>${escapeHtml(step.tool)}()</code></div>
            <div class="text-muted small text-break">${escapeHtml(JSON.stringify(step.output))}</div>
          </div>
        </div>`
      )
      .join("");

    // Potentially related / duplicate complaint warning
    const dupCard = document.getElementById("aiSimilarWarning");
    const dupList = document.getElementById("aiSimilarList");
    if (data.similar_reports && data.similar_reports.length > 0) {
      dupCard.classList.remove("d-none");
      dupList.innerHTML = data.similar_reports
        .map(
          (r) => `
          <div class="border rounded-2 p-2 mb-2 bg-white">
            <div class="d-flex justify-content-between align-items-center flex-wrap gap-1">
              <span class="fw-semibold">${escapeHtml(r.complaint_code)} — ${escapeHtml(r.title)}</span>
              <span class="badge bg-warning-subtle text-warning-emphasis">Similarity: ${Math.round(r.similarity_score * 100)}%</span>
            </div>
            <div class="small text-muted mt-1">
              Status: <strong>${escapeHtml(r.status)}</strong>
              ${r.distance_meters !== null && r.distance_meters !== undefined ? ` &middot; Distance: <strong>${Math.round(r.distance_meters)}m</strong>` : ""}
              &middot; ${escapeHtml(r.match_reason)}
            </div>
          </div>`
        )
        .join("");
    } else {
      dupCard.classList.add("d-none");
    }

    // Keep panel inputs editable=false initially until user clicks "Edit Details"
    setEditableState(false);
    panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function setEditableState(isEditable) {
    ["aiFieldTitle", "aiFieldCategory", "aiFieldStructuredDesc", "aiFieldPriority"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) {
        el.disabled = !isEditable;
        el.classList.toggle("bg-white", isEditable);
      }
    });
    if (editToggleBtn) {
      editToggleBtn.innerHTML = isEditable
        ? `<i class="bi bi-check2"></i> Done Editing`
        : `<i class="bi bi-pencil-square"></i> Edit Details`;
      editToggleBtn.dataset.editing = isEditable ? "1" : "0";
    }
  }

  async function runAnalysis() {
    errorBox.classList.add("d-none");
    const desc = (document.getElementById("description")?.value || "").trim();
    const title = (document.getElementById("title")?.value || "").trim();
    const category = document.getElementById("category")?.value || "";
    const locationText = (document.getElementById("location_text")?.value || "").trim();
    const lat = document.getElementById("latitude")?.value || null;
    const lng = document.getElementById("longitude")?.value || null;
    const photoInput = document.getElementById("photo");
    const hasPhoto = Boolean(photoInput && photoInput.files && photoInput.files.length > 0);

    if (desc.length < 8) {
      errorBox.textContent = "Please write a brief description of the issue (at least 8 characters) before running AI analysis.";
      errorBox.classList.remove("d-none");
      return;
    }

    spinner.classList.remove("d-none");
    analyzeBtn.disabled = true;
    if (reanalyzeBtn) reanalyzeBtn.disabled = true;

    try {
      const resp = await fetch("/api/ai/analyze", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": window.getCsrfToken(),
        },
        body: JSON.stringify({
          title,
          description: desc,
          category,
          location_text: locationText,
          latitude: lat,
          longitude: lng,
          has_photo: hasPhoto,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        errorBox.textContent = data.error || "Unable to analyze complaint right now.";
        errorBox.classList.remove("d-none");
        return;
      }
      renderAnalysis(data);
    } catch (err) {
      errorBox.textContent = "Network error while contacting the AI analysis endpoint.";
      errorBox.classList.remove("d-none");
    } finally {
      spinner.classList.add("d-none");
      analyzeBtn.disabled = false;
      if (reanalyzeBtn) reanalyzeBtn.disabled = false;
    }
  }

  analyzeBtn.addEventListener("click", runAnalysis);
  if (reanalyzeBtn) reanalyzeBtn.addEventListener("click", runAnalysis);

  if (editToggleBtn) {
    editToggleBtn.addEventListener("click", () => {
      const currentlyEditing = editToggleBtn.dataset.editing === "1";
      setEditableState(!currentlyEditing);
    });
  }

  if (approveBtn && reportForm) {
    approveBtn.addEventListener("click", () => {
      if (!latestAnalysis) return;

      // Apply citizen-reviewed AI values to main submission form while preserving original_description
      const aiTitle = document.getElementById("aiFieldTitle").value.trim();
      const aiCat = document.getElementById("aiFieldCategory").value;
      const aiStruct = document.getElementById("aiFieldStructuredDesc").value.trim();
      const aiPrio = document.getElementById("aiFieldPriority").value;
      const aiDept = document.getElementById("aiFieldDepartment").value;

      if (aiTitle) document.getElementById("title").value = aiTitle;
      if (aiCat) document.getElementById("category").value = aiCat;
      if (!document.getElementById("location_text").value.trim() && latestAnalysis.extracted_location) {
        document.getElementById("location_text").value = latestAnalysis.extracted_location;
      }

      latestAnalysis.normalized_title = aiTitle || latestAnalysis.normalized_title;
      latestAnalysis.category = aiCat || latestAnalysis.category;
      latestAnalysis.structured_description = aiStruct || latestAnalysis.structured_description;
      latestAnalysis.priority = aiPrio || latestAnalysis.priority;

      document.getElementById("ai_analysis_json").value = JSON.stringify(latestAnalysis);
      document.getElementById("ai_structured_description").value = aiStruct;
      document.getElementById("ai_priority").value = aiPrio;
      document.getElementById("ai_department").value = aiDept;
      document.getElementById("ai_approved").value = "1";

      // Submit the form cleanly for server-side validation and SQLite storage
      reportForm.requestSubmit();
    });
  }
});
