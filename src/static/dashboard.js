(() => {
    "use strict";

    const dateTimeFormat = new Intl.DateTimeFormat(undefined, {
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
        second: "2-digit",
    });
    const fullDateTimeFormat = new Intl.DateTimeFormat(undefined, {
        dateStyle: "full",
        timeStyle: "long",
    });
    const chartTimeFormat = new Intl.DateTimeFormat(undefined, {
        hour: "numeric",
        minute: "2-digit",
        second: "2-digit",
    });

    document.querySelectorAll("time[data-local-time]").forEach((element) => {
        const date = new Date(element.dateTime);
        if (!Number.isNaN(date.getTime())) {
            element.textContent = dateTimeFormat.format(date);
            element.title = fullDateTimeFormat.format(date);
        }
    });
    document.querySelectorAll(".timezone-label").forEach((element) => {
        element.textContent = "· local time";
    });

    const form = document.querySelector("#monitor-form");
    const target = document.querySelector("#url");
    const button = document.querySelector("#check-button");
    const reportButton = document.querySelector("#report-button");
    const message = document.querySelector("#check-message");
    const buttonLabel = button?.querySelector("[data-button-label]");
    let checking = false;

    const openReport = (url) => {
        window.location.assign(`/?${new URLSearchParams({ url })}`);
    };

    if (form && target && button && message && buttonLabel) {
        target.addEventListener("input", () => {
            target.removeAttribute("aria-invalid");
        });

        form.addEventListener("submit", async (event) => {
            if (event.submitter === reportButton && !checking) return;
            event.preventDefault();
            if (checking) return;

            const url = target.value.trim();
            const controller = new AbortController();
            const timeout = window.setTimeout(() => controller.abort(), 15000);
            checking = true;
            button.disabled = true;
            if (reportButton) reportButton.disabled = true;
            target.disabled = true;
            form.setAttribute("aria-busy", "true");
            button.classList.add("is-loading");
            buttonLabel.textContent = "Checking…";
            message.classList.remove("is-error");
            message.textContent = "Checking your website. This may take a few seconds.";

            try {
                const response = await fetch("/api/checks", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ url }),
                    signal: controller.signal,
                });

                const result = await response.json().catch(() => null);
                if (!response.ok) {
                    if (response.status === 400) target.setAttribute("aria-invalid", "true");
                    throw new Error(result?.error || "The check could not be saved. Please try again.");
                }
                if (!result?.url) throw new Error("The check finished, but its report could not be opened. Please try View report.");

                message.textContent = "Check saved. Updating your report…";
                openReport(result.url);
            } catch (error) {
                message.classList.add("is-error");
                if (error.name === "AbortError") {
                    message.textContent = "The check took too long. Refresh to see whether it completed.";
                } else if (error instanceof TypeError) {
                    message.textContent = "Could not connect to PulseTrack. Check your connection and try again.";
                } else {
                    message.textContent = error.message || "Something went wrong. Please try again.";
                }
                checking = false;
                button.disabled = false;
                if (reportButton) reportButton.disabled = false;
                target.disabled = false;
                form.setAttribute("aria-busy", "false");
                button.classList.remove("is-loading");
                buttonLabel.textContent = "Run check";
            } finally {
                window.clearTimeout(timeout);
            }
        });
    }

    const canvas = document.querySelector("#response-time-chart");
    const chartData = document.querySelector("#response-time-data");
    const chartUnavailable = document.querySelector("#chart-unavailable");

    const showChartFallback = (text, title = "Chart unavailable") => {
        if (canvas) canvas.hidden = true;
        if (chartUnavailable) {
            chartUnavailable.hidden = false;
            const heading = chartUnavailable.querySelector("h3");
            const description = chartUnavailable.querySelector("p");
            if (heading) heading.textContent = title;
            if (description && text) description.textContent = text;
        }
    };

    if (!canvas || !chartData) return;
    if (!window.Chart) {
        showChartFallback("The chart could not load. You can still view every result in Recent checks below.");
        return;
    }

    try {
        const checks = JSON.parse(chartData.textContent);
        if (!checks.some((check) => Number.isFinite(check.response_time_ms))) {
            showChartFallback("These checks did not return a response time. See their results below or run another check.", "No response times yet");
            return;
        }

        const formatChartTime = (check) => {
            const date = new Date(check.checked_at);
            return Number.isNaN(date.getTime()) ? `#${check.id}` : chartTimeFormat.format(date);
        };
        const pointColors = checks.map((check) => (
            !check.error && check.status_code >= 200 && check.status_code < 300
                ? "#087f5b" : "#b7791f"
        ));

        new Chart(canvas, {
            type: "line",
            data: {
                labels: checks.map(formatChartTime),
                datasets: [{
                    label: "Response time",
                    data: checks.map((check) => (
                        Number.isFinite(check.response_time_ms) ? check.response_time_ms : null
                    )),
                    borderColor: "#087f5b",
                    backgroundColor: ({ chart }) => {
                        if (!chart.chartArea) return "rgba(8, 127, 91, 0.06)";
                        const gradient = chart.ctx.createLinearGradient(
                            0, chart.chartArea.top, 0, chart.chartArea.bottom,
                        );
                        gradient.addColorStop(0, "rgba(8, 127, 91, 0.14)");
                        gradient.addColorStop(1, "rgba(8, 127, 91, 0.01)");
                        return gradient;
                    },
                    borderWidth: 2.5,
                    fill: true,
                    tension: 0.25,
                    cubicInterpolationMode: "monotone",
                    pointRadius: 3.5,
                    pointHoverRadius: 5.5,
                    pointBorderWidth: 2,
                    pointBorderColor: "#ffffff",
                    pointBackgroundColor: pointColors,
                    pointHoverBackgroundColor: pointColors,
                    spanGaps: false,
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: window.matchMedia("(prefers-reduced-motion: reduce)").matches
                    ? false : { duration: 450 },
                interaction: { mode: "index", intersect: false },
                font: { family: '"Segoe UI", system-ui, sans-serif' },
                layout: { padding: { top: 10, right: 10 } },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        backgroundColor: "#162c25",
                        titleColor: "#ffffff",
                        bodyColor: "#dce9e3",
                        padding: 12,
                        cornerRadius: 9,
                        displayColors: false,
                        callbacks: {
                            title: (items) => {
                                const check = checks[items[0].dataIndex];
                                const date = new Date(check.checked_at);
                                return Number.isNaN(date.getTime())
                                    ? `Check #${check.id}` : dateTimeFormat.format(date);
                            },
                            label: (context) => `${context.parsed.y} ms response time`,
                            afterLabel: (context) => {
                                const check = checks[context.dataIndex];
                                return check.error || (check.status_code != null
                                    ? `HTTP ${check.status_code} · Check #${check.id}`
                                    : `Check #${check.id}`);
                            },
                        },
                    },
                },
                scales: {
                    x: {
                        grid: { display: false },
                        border: { display: false },
                        ticks: {
                            color: "#7d8884",
                            maxTicksLimit: 5,
                            maxRotation: 0,
                            padding: 12,
                            font: { size: 11, family: '"Segoe UI", system-ui, sans-serif' },
                        },
                    },
                    y: {
                        beginAtZero: true,
                        border: { display: false },
                        grid: { color: "#edf0ef", drawTicks: false },
                        ticks: {
                            color: "#7d8884",
                            maxTicksLimit: 5,
                            padding: 12,
                            callback: (value) => `${value} ms`,
                            font: { size: 11, family: '"Segoe UI", system-ui, sans-serif' },
                        },
                    },
                },
            },
        });
    } catch {
        showChartFallback("The chart is unavailable. Your results are listed in Recent checks below.");
    }
})();
