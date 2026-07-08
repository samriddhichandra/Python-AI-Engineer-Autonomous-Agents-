const samples = {
  standard:
    "Write meeting minutes for our weekly engineering sync. We discussed the Q3 sprint progress, decided to delay the payments API launch by one week due to a security review, and assigned Priya to finish the retry-logic fix by Friday.",
  complex:
    "We need something for the new client onboarding initiative, make it look professional and exec-ready. Should probably cover timeline and budget but honestly we haven't finalized the client name, the budget keeps changing between finance and sales, and nobody has agreed on whether this launches in 4 weeks or 8 weeks -- just use your best judgment and put together whatever makes sense.",
  technical:
    "Create a technical design document for a document-generation API. Include architecture, API contracts, retry behavior, failure modes, rollout plan, and risks for an internal engineering audience.",
};

const requestInput = document.querySelector("#requestInput");
const runButton = document.querySelector("#runButton");
const clearButton = document.querySelector("#clearButton");
const progressBar = document.querySelector("#progressBar");
const runState = document.querySelector("#runState");
const healthDot = document.querySelector("#healthDot");
const healthText = document.querySelector("#healthText");
const resultTitle = document.querySelector("#resultTitle");
const summaryText = document.querySelector("#summaryText");
const downloadLink = document.querySelector("#downloadLink");
const planList = document.querySelector("#planList");
const traceList = document.querySelector("#traceList");
const assumptionList = document.querySelector("#assumptionList");
const docType = document.querySelector("#docType");
const llmMode = document.querySelector("#llmMode");
const stepCount = document.querySelector("#stepCount");
const planPill = document.querySelector("#planPill");
const tracePill = document.querySelector("#tracePill");
const assumptionPill = document.querySelector("#assumptionPill");

let progressTimer;

function setSample(name) {
  requestInput.value = samples[name];
  document.querySelectorAll(".sample").forEach((button) => {
    button.classList.toggle("active", button.dataset.sample === name);
  });
}

function setProgress(value) {
  progressBar.style.width = `${value}%`;
}

function beginRunUi() {
  runButton.disabled = true;
  runButton.innerHTML = '<span class="button-icon">■</span> Working';
  runState.textContent = "Planning";
  setProgress(12);
  planPill.textContent = "Running";
  tracePill.textContent = "Running";
  summaryText.textContent = "The agent is classifying the request, planning sections, executing each step, and assembling the Word file.";
  downloadLink.classList.add("disabled");
  downloadLink.setAttribute("aria-disabled", "true");
  downloadLink.href = "#";

  const states = [
    [1200, "Planning", 30],
    [2600, "Executing", 58],
    [4200, "Building DOCX", 82],
  ];
  let index = 0;
  progressTimer = window.setInterval(() => {
    const next = states[index];
    if (!next) return;
    runState.textContent = next[1];
    setProgress(next[2]);
    index += 1;
  }, 1200);
}

function finishRunUi() {
  window.clearInterval(progressTimer);
  setProgress(100);
  runState.textContent = "Complete";
  runButton.disabled = false;
  runButton.innerHTML = '<span class="button-icon">▶</span> Run Agent';
}

function failRunUi(message) {
  window.clearInterval(progressTimer);
  setProgress(0);
  runState.textContent = "Needs attention";
  runButton.disabled = false;
  runButton.innerHTML = '<span class="button-icon">▶</span> Run Agent';
  summaryText.textContent = message;
  tracePill.textContent = "Error";
}

function renderPlan(items) {
  planList.innerHTML = "";
  items.forEach((item, index) => {
    const li = document.createElement("li");
    const num = document.createElement("span");
    const text = document.createElement("span");
    num.className = "step-num";
    num.textContent = index + 1;
    text.textContent = item;
    li.append(num, text);
    planList.appendChild(li);
  });
  planPill.textContent = `${items.length} steps`;
}

function renderTrace(items) {
  traceList.innerHTML = "";
  items.forEach((item) => {
    const row = document.createElement("div");
    const status = document.createElement("span");
    const body = document.createElement("div");
    const title = document.createElement("p");
    const detail = document.createElement("p");

    row.className = "trace-item";
    status.className = `trace-status ${item.status}`;
    status.textContent = item.status;
    title.className = "trace-title";
    detail.className = "trace-detail";
    title.textContent = `${item.step}. ${item.name}`;
    detail.textContent = item.detail || "Completed";
    body.append(title, detail);
    row.append(status, body);
    traceList.appendChild(row);
  });
  tracePill.textContent = `${items.length} events`;
}

function renderAssumptions(items) {
  assumptionList.innerHTML = "";
  if (!items.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "No assumptions were needed for this request.";
    assumptionList.appendChild(empty);
  } else {
    items.forEach((item) => {
      const li = document.createElement("li");
      li.textContent = item;
      assumptionList.appendChild(li);
    });
  }
  assumptionPill.textContent = items.length;
}

function renderResponse(data) {
  resultTitle.textContent = data.title;
  summaryText.textContent = data.summary;
  docType.textContent = data.document_type;
  llmMode.textContent = data.llm_mode;
  stepCount.textContent = data.plan.length;
  downloadLink.href = data.download_url;
  downloadLink.classList.remove("disabled");
  downloadLink.removeAttribute("aria-disabled");
  renderPlan(data.plan);
  renderTrace(data.execution_log);
  renderAssumptions(data.assumptions);
}

async function checkHealth() {
  try {
    const response = await fetch("/health");
    if (!response.ok) throw new Error("API returned an error");
    healthDot.classList.add("ok");
    healthDot.classList.remove("bad");
    healthText.textContent = "API online";
  } catch (error) {
    healthDot.classList.add("bad");
    healthDot.classList.remove("ok");
    healthText.textContent = "API offline";
  }
}

async function runAgent() {
  const request = requestInput.value.trim();
  if (!request) {
    failRunUi("Enter a document request before running the agent.");
    return;
  }

  beginRunUi();
  try {
    const response = await fetch("/agent", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ request }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || "The API could not complete the request.");
    }
    renderResponse(data);
    finishRunUi();
  } catch (error) {
    failRunUi(error.message);
  }
}

document.querySelectorAll(".sample").forEach((button) => {
  button.addEventListener("click", () => setSample(button.dataset.sample));
});

runButton.addEventListener("click", runAgent);
clearButton.addEventListener("click", () => {
  requestInput.value = "";
  requestInput.focus();
});

setSample("standard");
checkHealth();
