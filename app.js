document.addEventListener("DOMContentLoaded", () => {
    const button = document.getElementById("researchButton");
    const topicInput = document.getElementById("topic");
    const status = document.getElementById("status");
    const progressSection = document.getElementById("progressSection");
    const resultSection = document.getElementById("resultSection");
    const reportContent = document.getElementById("reportContent");
    const errorBox = document.getElementById("error");
    const characterCount = document.getElementById("characterCount");
    const activityContainer = document.getElementById("activity");
    const fileInput = document.getElementById("fileInput");
    const fileInfo = document.getElementById("fileInfo");
    const removeFile = document.getElementById("removeFile");
    let docId = "";
    let lastReport = "";
    let lastTopic = "";

    // NEW: upload a document
    document.getElementById("uploadButton").addEventListener("click", () => fileInput.click());
    fileInput.addEventListener("change", async () => {
        const file = fileInput.files[0];
        if (!file) return;
        fileInfo.textContent = `Reading ${file.name}...`;
        const form = new FormData();
        form.append("file", file);
        try {
            const r = await fetch("/upload", { method: "POST", body: form });
            const data = await r.json();
            if (!r.ok) throw new Error(data.detail || "Upload failed");
            docId = data.doc_id;
            fileInfo.textContent = `Attached: ${data.name} (${data.chars.toLocaleString()} characters read)`;
            removeFile.classList.remove("hidden");
            if (!topicInput.value.trim()) topicInput.value = `Summarise ${data.name} and list its key findings`;
        } catch (e) {
            docId = "";
            fileInfo.textContent = e.message;
        }
    });
    removeFile.addEventListener("click", () => {
        docId = "";
        fileInput.value = "";
        removeFile.classList.add("hidden");
        fileInfo.textContent = "Optional: attach a PDF, Word, Excel, CSV or TXT file and the agent will research from it.";
    });

    // Download any file (PDF, audio, video, PowerPoint, Power BI).
    // Inside Google Sites the page sits in a frame that blocks downloads, so the file
    // is prepared on the server and opened in a new tab, where the download works.
    const inFrame = (() => { try { return window.self !== window.top; } catch (e) { return true; } })();
    const LABELS = { pdf: "Making PDF...", video: "Making video (1-3 min)...", audio: "Making audio...",
                     ppt: "Making slides...", powerbi: "Making Power BI file..." };

    async function downloadMedia(kind, button, fileName) {
        if (!lastReport) { alert("Run a research first."); return; }
        let tab = null;
        if (inFrame) {   // open the tab now, while the click still counts
            tab = window.open("", "_blank");
            if (tab) tab.document.write("<p style='font-family:sans-serif;padding:30px'>Diamond AI Agent is preparing <b>" +
                fileName + "</b>... Please keep this tab open. Video can take 1 to 3 minutes.</p>");
        }
        const old = button.textContent;
        button.disabled = true;
        button.textContent = LABELS[kind] || "Working...";
        try {
            const r = await fetch("/" + kind + "?link=1", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    title: lastTopic.slice(0, 90) || "Diamond AI Agent Report",
                    markdown: lastReport,
                    lang: document.getElementById("mediaLang").value,
                }),
            });
            if (!r.ok) {
                const msg = "Could not create the " + kind + ": " + (await r.text());
                if (tab) tab.close();
                alert(msg);
                return;
            }
            const info = await r.json();
            const url = new URL(info.url, window.location.href).href;
            if (tab) {
                tab.location.href = url;
            } else if (inFrame) {
                window.open(url, "_blank");
            } else {
                const a = document.createElement("a");
                a.href = url;
                a.download = fileName;
                document.body.appendChild(a);
                a.click();
                a.remove();
            }
            button.textContent = "Downloaded";
            await new Promise(res => setTimeout(res, 1500));
        } catch (e) {
            if (tab) tab.close();
            alert("Network problem, please try again: " + e);
        } finally {
            button.disabled = false;
            button.textContent = old;
        }
    }
    const pdfBtn = document.getElementById("pdfButton");
    pdfBtn.addEventListener("click", () => downloadMedia("pdf", pdfBtn, "Diamond_AI_Report.pdf"));
    const audioBtn = document.getElementById("audioButton");
    const videoBtn = document.getElementById("videoButton");
    audioBtn.addEventListener("click", () => downloadMedia("audio", audioBtn, "Diamond_AI_Audio.mp3"));
    videoBtn.addEventListener("click", () => downloadMedia("video", videoBtn, "Diamond_AI_Video.mp4"));
    const pptBtn = document.getElementById("pptButton");
    const pbiBtn = document.getElementById("powerbiButton");
    pptBtn.addEventListener("click", () => downloadMedia("ppt", pptBtn, "Diamond_AI_Slides.pptx"));
    pbiBtn.addEventListener("click", () => downloadMedia("powerbi", pbiBtn, "Diamond_AI_PowerBI_Data.xlsx"));

    // Input character counter
    topicInput.addEventListener("input", () => {
        const length = topicInput.value.length;
        characterCount.textContent = `${length} characters`;
    });

    // Start Button Listener
    button.addEventListener("click", async () => {
        const topic = topicInput.value.trim();

        if (!topic) {
            errorBox.textContent = "Please enter a research topic.";
            errorBox.classList.remove("hidden");
            return;
        }

        errorBox.classList.add("hidden");
        resultSection.classList.add("hidden");
        progressSection.classList.remove("hidden");

        button.disabled = true;
        button.textContent = "Researching...";
        status.textContent = "Your research agent is working...";

        try {
            await startResearch(topic);
        } catch (error) {
            errorBox.textContent = error.message;
            errorBox.classList.remove("hidden");
        } finally {
            button.disabled = false;
            button.innerHTML = "<span>✦</span> Start Research";
        }
    });

    async function startResearch(topic) {
        activityContainer.innerHTML = "";
        reportContent.innerHTML = "";
        status.textContent = "Starting research...";

        lastTopic = topic;
        const response = await fetch(`/research?topic=${encodeURIComponent(topic)}&doc_id=${encodeURIComponent(docId)}`);

        if (!response.ok) {
            throw new Error("Unable to start research execution.");
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
            const { value, done } = await reader.read();

            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const events = buffer.split("\n\n");
            buffer = events.pop();

            for (const event of events) {
                if (!event.startsWith("data: ")) continue;

                try {
                    const json = event.substring(6);
                    const data = JSON.parse(json);
                    handleResearchEvent(data);
                } catch (e) {
                    console.error("Failed to parse event data:", e);
                }
            }
        }
    }

    function handleResearchEvent(event) {
        if (event.type === "plan") {
            status.textContent = "Research plan created.";
            addActivity("✓", "Research plan created");
            return;
        }

        if (event.type === "step") {
            addActivity("●", event.message);
            return;
        }

        if (event.type === "tool") {
            addActivity("●", event.message);
            status.textContent = event.message;
            return;
        }

        if (event.type === "tool_complete") {
            addActivity("✓", event.message);
            return;
        }

        if (event.type === "verification") {
            addActivity("✓", event.message);
            return;
        }

        if (event.type === "complete") {
            progressSection.classList.add("hidden");
            resultSection.classList.remove("hidden");
            renderReport(event.report);
            status.textContent = "Research completed.";
            return;
        }

        if (event.type === "error") {
            errorBox.textContent = event.message;
            errorBox.classList.remove("hidden");
            progressSection.classList.add("hidden");
        }
    }

    function addActivity(icon, message) {
        const item = document.createElement("div");
        item.className = "activity-item";
        item.innerHTML = `
            <span class="activity-icon">${icon}</span>
            <span>${escapeHtml(message)}</span>
        `;
        activityContainer.appendChild(item);
    }

    function renderReport(report) {
        if (!report) return;
        lastReport = report;
        if (window.marked) {
            reportContent.innerHTML = marked.parse(report);
            return;
        }

        const lines = report.split("\n");
        let html = "";

        for (const line of lines) {
            const text = line.trim();
            if (!text) continue;

            if (text.startsWith("# ")) {
                html += `<h1>${escapeHtml(text.substring(2))}</h1>`;
            } else if (text.startsWith("## ")) {
                html += `<h2>${escapeHtml(text.substring(3))}</h2>`;
            } else if (text.startsWith("### ")) {
                html += `<h3>${escapeHtml(text.substring(4))}</h3>`;
            } else if (text.startsWith("- ")) {
                html += `<div class="report-bullet"><span>•</span><span>${escapeHtml(text.substring(2))}</span></div>`;
            } else {
                html += `<p>${escapeHtml(text)}</p>`;
            }
        }

        reportContent.innerHTML = html;
    }

    function escapeHtml(string) {
        return String(string)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");
    }
});