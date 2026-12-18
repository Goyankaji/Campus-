/* =========================================================
   CAMPUS ADMIN
   PLACEMENT ANALYTICS
========================================================= */

document.addEventListener("DOMContentLoaded", () => {

    let placementTrendChart = null;
    let packageChart = null;
    let selectionChart = null;

    const state = {
        data: null
    };


    /* =====================================================
       INITIAL LOAD
    ====================================================== */

    loadAnalytics();


    /* =====================================================
       FILTER EVENTS
    ====================================================== */

    document
        .getElementById("applyFiltersBtn")
        ?.addEventListener("click", () => {
            loadAnalytics();
        });


    document
        .getElementById("resetFiltersBtn")
        ?.addEventListener("click", () => {

            document.getElementById("sessionFilter").value = "";
            document.getElementById("branchFilter").value = "";
            document.getElementById("companyFilter").value = "";
            document.getElementById("yearFilter").value = "";

            loadAnalytics();
        });


    document
        .getElementById("companyLimit")
        ?.addEventListener("change", () => {

            if (state.data) {
                renderCompanyAnalytics(
                    state.data.company_wise || []
                );
            }
        });


    document
        .getElementById("funnelDrive")
        ?.addEventListener("change", () => {

            loadAnalytics();
        });


    document
        .getElementById("trendYearRange")
        ?.addEventListener("change", () => {

            if (state.data) {
                renderTrend(state.data.year_wise || []);
            }
        });


    /* =====================================================
       MAIN API
    ====================================================== */

    async function loadAnalytics() {

        setLoadingState();

        try {

            const params = new URLSearchParams();

            const session =
                document.getElementById("sessionFilter").value;

            const branch =
                document.getElementById("branchFilter").value;

            const company =
                document.getElementById("companyFilter").value;

            const year =
                document.getElementById("yearFilter").value;

            const drive =
                document.getElementById("funnelDrive").value;


            if (session) {
                params.append("session_id", session);
            }

            if (branch) {
                params.append("branch_id", branch);
            }

            if (company) {
                params.append("company_id", company);
            }

            if (year) {
                params.append("year", year);
            }

            if (drive) {
                params.append("drive_id", drive);
            }


            const response = await fetch(
                `/api/admin/placement-analytics?${params.toString()}`,
                {
                    method: "GET",
                    headers: {
                        "Accept": "application/json"
                    }
                }
            );


            const result = await response.json();


            if (!response.ok || !result.success) {
                throw new Error(
                    result.error ||
                    "Unable to load placement analytics."
                );
            }


            state.data = result;


            populateFilters(result.filters || {});

            renderKPIs(result.kpis || {});

            renderTrend(result.year_wise || []);

            renderBranchAnalytics(
                result.branch_wise || []
            );

            renderCompanyAnalytics(
                result.company_wise || []
            );

            renderPackageChart(
                result.package_distribution || []
            );

            renderSelectionChart(
                result.placement_status || result.application_funnel || {}
            );

            renderRoundFunnel(
                result.round_funnel || []
            );

            renderDrivePerformance(
                result.drive_wise || []
            );


        } catch (error) {

            console.error(
                "PLACEMENT ANALYTICS ERROR:",
                error
            );

            showErrorState(error.message);
        }
    }


    /* =====================================================
       FILTERS
    ====================================================== */

    function populateFilters(filters) {

        populateSelect(
            "sessionFilter",
            filters.sessions || [],
            "session_id",
            "session_name",
            "All Sessions"
        );


        populateSelect(
            "branchFilter",
            filters.branches || [],
            "branch_id",
            "branch_name",
            "All Branches"
        );


        populateSelect(
            "companyFilter",
            filters.companies || [],
            "company_id",
            "company_name",
            "All Companies"
        );


        populateSelect(
            "yearFilter",
            filters.years || [],
            "year",
            "year",
            "All Years"
        );


        populateSelect(
            "funnelDrive",
            filters.drives || [],
            "drive_id",
            "drive_name",
            "All Drives"
        );
    }


    function populateSelect(
        id,
        items,
        valueKey,
        labelKey,
        defaultLabel
    ) {

        const select =
            document.getElementById(id);

        if (!select) {
            return;
        }


        const currentValue =
            select.value;


        select.innerHTML =
            `<option value="">${defaultLabel}</option>`;


        items.forEach(item => {

            const option =
                document.createElement("option");

            option.value =
                item[valueKey] ?? "";

            option.textContent =
                item[labelKey] ?? "";


            select.appendChild(option);
        });


        const exists =
            [...select.options]
                .some(option =>
                    option.value === currentValue
                );


        if (exists) {
            select.value = currentValue;
        }
    }


    /* =====================================================
       KPI
    ====================================================== */

    function renderKPIs(kpis) {

        setText(
            "totalDrives",
            formatNumber(kpis.total_drives ?? 0)
        );

        const eligibleVal = kpis.total_eligible_students;
        setText(
            "totalApplications",
            eligibleVal !== null && eligibleVal !== undefined
                ? formatNumber(eligibleVal)
                : "—"
        );

        const placedVal = kpis.unique_on_campus_students ?? kpis.total_selected;
        setText(
            "totalSelected",
            placedVal !== null && placedVal !== undefined
                ? formatNumber(placedVal)
                : "—"
        );

        const rateVal = kpis.overall_placement_rate ?? kpis.placement_rate ?? kpis.selection_rate;
        setText(
            "selectionRate",
            rateVal !== null && rateVal !== undefined
                ? `${number(rateVal)}%`
                : "—"
        );

        setText(
            "averagePackage",
            kpis.average_package !== null && kpis.average_package !== undefined
                ? `${number(kpis.average_package)} LPA`
                : "—"
        );

        setText(
            "highestPackage",
            kpis.highest_package !== null && kpis.highest_package !== undefined
                ? `${number(kpis.highest_package)} LPA`
                : "—"
        );

        const heldCount = kpis.held_drives ?? kpis.completed_drives ?? 0;
        const pendingCount = kpis.pending_drives ?? 0;
        setText(
            "drivesChange",
            `${formatNumber(heldCount)} Held · ${formatNumber(pendingCount)} Pending`
        );

        if (kpis.on_campus_selection_records !== undefined) {
            setText(
                "selectedChange",
                `${formatNumber(kpis.on_campus_selection_records)} offers · ${formatNumber(kpis.dual_placement_students ?? 0)} dual · ${formatNumber(kpis.off_campus_students ?? 0)} off-campus`
            );
        }

        if (kpis.on_campus_placement_rate !== null && kpis.on_campus_placement_rate !== undefined) {
            setText(
                "rateChange",
                `${formatNumber(kpis.total_unique_placed ?? 0)} / ${formatNumber(eligibleVal ?? 0)} (${number(kpis.on_campus_placement_rate)}% on-campus)`
            );
        }
    }


    /* =====================================================
       YEAR TREND
    ====================================================== */

    function renderTrend(rows) {

        const range =
            Number(
                document.getElementById(
                    "trendYearRange"
                )?.value || 12
            );


        let data =
            [...rows].sort((a, b) => {
                const na = Number(a.year);
                const nb = Number(b.year);
                if (!Number.isNaN(na) && !Number.isNaN(nb)) {
                    return na - nb;
                }
                return 0;
            });


        if (data.length > range) {
            data =
                data.slice(-range);
        }


        const labels =
            data.map(row => row.year);


        const placed =
            data.map(
                row =>
                    Number(
                        row.placed_students || 0
                    )
            );


        const rates =
            data.map(
                row =>
                    Number(
                        row.selection_rate || 0
                    )
            );


        const ctx =
            document
                .getElementById(
                    "placementTrendChart"
                );


        if (!ctx) {
            return;
        }


        if (placementTrendChart) {
            placementTrendChart.destroy();
        }


        placementTrendChart =
            new Chart(ctx, {

                type: "bar",

                data: {

                    labels,

                    datasets: [

                        {
                            label: "Placed Students",

                            data: placed,

                            backgroundColor:
                                "rgba(105, 71, 255, 0.82)",

                            borderRadius: 3,

                            yAxisID: "y"
                        },

                        {
                            label: "Selection Rate",

                            data: rates,

                            type: "line",

                            borderColor:
                                "#ffffff",

                            backgroundColor:
                                "#ffffff",

                            borderWidth: 2,

                            pointRadius: 3,

                            pointBackgroundColor:
                                "#ffffff",

                            tension: .35,

                            yAxisID: "y1"
                        }

                    ]
                },


                options: {

                    responsive: true,

                    maintainAspectRatio: false,

                    interaction: {
                        mode: "index",
                        intersect: false
                    },

                    plugins: {

                        legend: {
                            labels: {
                                color:
                                    getCss(
                                        "--analytics-text"
                                    ),
                                font: {
                                    size: 10
                                }
                            }
                        }

                    },


                    scales: {

                        x: {
                            ticks: {
                                color:
                                    getCss(
                                        "--analytics-muted"
                                    ),
                                font: {
                                    size: 9
                                }
                            },

                            grid: {
                                color:
                                    getGridColor()
                            }
                        },


                        y: {

                            beginAtZero: true,

                            ticks: {
                                color:
                                    getCss(
                                        "--analytics-muted"
                                    ),
                                font: {
                                    size: 9
                                }
                            },

                            grid: {
                                color:
                                    getGridColor()
                            }
                        },


                        y1: {

                            beginAtZero: true,

                            position: "right",

                            ticks: {
                                callback:
                                    value =>
                                        `${value}%`,

                                color:
                                    getCss(
                                        "--analytics-muted"
                                    ),

                                font: {
                                    size: 9
                                }
                            },

                            grid: {
                                drawOnChartArea:
                                    false
                            }

                        }

                    }

                }

            });
    }


    /* =====================================================
       BRANCH ANALYTICS
    ====================================================== */

    function renderBranchAnalytics(rows) {

        const container =
            document.getElementById(
                "branchAnalytics"
            );


        if (!container) {
            return;
        }


        if (!rows.length) {

            container.innerHTML =
                emptyMessage(
                    "No branch placement data available."
                );

            return;
        }


        const max =
            Math.max(
                ...rows.map(
                    row =>
                        Number(
                            row.placed_students || 0
                        )
                ),
                1
            );


        container.innerHTML =
            rows.map(row => {

                const value =
                    Number(
                        row.placed_students || 0
                    );


                const percentage =
                    (value / max) * 100;


                return `
                    <div class="analytics-list-row">

                        <div
                            class="analytics-list-name"
                            title="${escapeHtml(
                                row.branch_name || "Unknown"
                            )}"
                        >
                            ${escapeHtml(
                                row.branch_name || "Unknown"
                            )}
                        </div>

                        <div class="analytics-bar">
                            <div
                                class="analytics-bar-fill"
                                style="width:${percentage}%"
                            ></div>
                        </div>

                        <div class="analytics-list-value">
                            ${formatNumber(value)}
                        </div>

                    </div>
                `;

            }).join("");
    }


    /* =====================================================
       COMPANY ANALYTICS
    ====================================================== */

    function renderCompanyAnalytics(rows) {

        const container =
            document.getElementById(
                "companyAnalytics"
            );


        if (!container) {
            return;
        }


        const limit =
            Number(
                document.getElementById(
                    "companyLimit"
                )?.value || 8
            );


        const data =
            rows.slice(0, limit);


        if (!data.length) {

            container.innerHTML =
                emptyMessage(
                    "No company selection data available."
                );

            return;
        }


        const max =
            Math.max(
                ...data.map(
                    row =>
                        Number(
                            row.selected_students || 0
                        )
                ),
                1
            );


        container.innerHTML =
            data.map(row => {

                const value =
                    Number(
                        row.selected_students || 0
                    );


                const percentage =
                    (value / max) * 100;


                return `
                    <div class="analytics-list-row">

                        <div
                            class="analytics-list-name"
                            title="${escapeHtml(
                                row.company_name || "Unknown"
                            )}"
                        >
                            ${escapeHtml(
                                row.company_name || "Unknown"
                            )}
                        </div>

                        <div class="analytics-bar">
                            <div
                                class="analytics-bar-fill"
                                style="width:${percentage}%"
                            ></div>
                        </div>

                        <div class="analytics-list-value">
                            ${formatNumber(value)}
                        </div>

                    </div>
                `;

            }).join("");
    }


    /* =====================================================
       PACKAGE CHART
    ====================================================== */

    function renderPackageChart(rows) {

        const ctx =
            document.getElementById(
                "packageChart"
            );


        if (!ctx) {
            return;
        }


        if (packageChart) {
            packageChart.destroy();
        }


        const labels =
            rows.map(row => row.range_label);


        const values =
            rows.map(
                row =>
                    Number(
                        row.student_count || 0
                    )
            );


        const total =
            values.reduce(
                (sum, value) =>
                    sum + value,
                0
            );


        setText(
            "packageStudents",
            formatNumber(total)
        );


        packageChart =
            new Chart(ctx, {

                type: "doughnut",

                data: {

                    labels,

                    datasets: [{
                        data: values,

                        backgroundColor: [
                            "#7048ff",
                            "#3197ff",
                            "#19cddd",
                            "#ffbf3f",
                            "#f64ba7"
                        ],

                        borderWidth: 0
                    }]
                },

                options: {

                    responsive: true,

                    maintainAspectRatio: false,

                    cutout: "68%",

                    plugins: {
                        legend: {
                            display: false
                        }
                    }
                }
            });


        const legend =
            document.getElementById(
                "packageLegend"
            );


        if (legend) {

            legend.innerHTML =
                rows.map(
                    (row, index) => `

                    <div class="legend-row">

                        <span
                            class="legend-dot"
                            style="
                                background:
                                ${[
                                    "#7048ff",
                                    "#3197ff",
                                    "#19cddd",
                                    "#ffbf3f",
                                    "#f64ba7"
                                ][index % 5]}
                            "
                        ></span>

                        <span class="legend-label">
                            ${escapeHtml(
                                row.range_label
                            )}
                        </span>

                        <span class="legend-value">
                            ${number(
                                row.percentage
                            )}%
                        </span>

                    </div>

                `
                ).join("");
        }
    }


    /* =====================================================
       SELECTION CHART
    ====================================================== */

    function renderSelectionChart(statusData) {

        const ctx =
            document.getElementById(
                "selectionChart"
            );


        if (!ctx) {
            return;
        }


        if (selectionChart) {
            selectionChart.destroy();
        }


        const onCampus =
            Number(
                statusData.on_campus_unique ?? statusData.selected ?? 0
            );


        const offCampus =
            Number(
                statusData.off_campus_unique ?? statusData.in_process ?? 0
            );


        const yetToPlace =
            Number(
                statusData.yet_to_place ?? statusData.rejected ?? 0
            );


        const total =
            onCampus +
            offCampus +
            yetToPlace;


        setText(
            "selectionApplications",
            formatNumber(total)
        );


        selectionChart =
            new Chart(ctx, {

                type: "doughnut",

                data: {

                    labels: [
                        "On-Campus Placed",
                        "Off-Campus Placed",
                        "Yet to Place"
                    ],

                    datasets: [{

                        data: [
                            onCampus,
                            offCampus,
                            yetToPlace
                        ],

                        backgroundColor: [
                            "#19d98c",
                            "#3197ff",
                            "#f64ba7"
                        ],

                        borderWidth: 0

                    }]
                },

                options: {

                    responsive: true,

                    maintainAspectRatio: false,

                    cutout: "68%",

                    plugins: {
                        legend: {
                            display: false
                        }
                    }

                }

            });


        const legend =
            document.getElementById(
                "selectionLegend"
            );


        if (legend) {

            legend.innerHTML = [

                ["On-Campus Placed", onCampus, "#19d98c"],
                ["Off-Campus Placed", offCampus, "#3197ff"],
                ["Yet to Place", yetToPlace, "#f64ba7"]

            ].map(item => {

                const percentage =
                    total
                        ? (item[1] / total) * 100
                        : 0;


                return `
                    <div class="legend-row">

                        <span
                            class="legend-dot"
                            style="background:${item[2]}"
                        ></span>

                        <span class="legend-label">
                            ${item[0]}
                        </span>

                        <span class="legend-value">
                            ${formatNumber(item[1])} (${number(percentage)}%)
                        </span>

                    </div>
                `;

            }).join("");
        }
    }


    /* =====================================================
       ROUND FUNNEL
    ====================================================== */

    function renderRoundFunnel(rows) {

        const container =
            document.getElementById(
                "roundFunnel"
            );


        if (!container) {
            return;
        }


        if (!rows.length) {

            container.innerHTML =
                emptyMessage(
                    "Round-wise ATS applicant counts (Test / GD / PI) for PCE are not recorded in the Batch 2027 Excel workbook."
                );

            return;
        }


        const max =
            Math.max(
                ...rows.map(
                    row =>
                        Number(
                            row.total_students || 0
                        )
                ),
                1
            );


        container.innerHTML =
            rows.map(row => {

                const value =
                    Number(
                        row.total_students || 0
                    );


                const width =
                    (value / max) * 100;


                return `
                    <div class="funnel-row">

                        <div class="funnel-label">
                            ${escapeHtml(
                                row.round_name ||
                                `Round ${row.round_number}`
                            )}
                        </div>

                        <div class="funnel-bar-area">

                            <div
                                class="funnel-bar"
                                style="width:${width}%"
                            ></div>

                        </div>

                        <div class="funnel-value">
                            ${formatNumber(value)}
                        </div>

                    </div>
                `;

            }).join("");
    }


    /* =====================================================
       DRIVE PERFORMANCE
    ====================================================== */

    function renderDrivePerformance(rows) {

        const tbody =
            document.getElementById(
                "drivePerformanceBody"
            );


        if (!tbody) {
            return;
        }


        if (!rows.length) {

            tbody.innerHTML = `
                <tr>
                    <td
                        colspan="9"
                        class="loading-row"
                    >
                        No drive performance data available.
                    </td>
                </tr>
            `;

            return;
        }


        tbody.innerHTML =
            rows.map((row, index) => {

                const pgJiet = row.pg_jiet_placed !== null && row.pg_jiet_placed !== undefined
                    ? formatNumber(row.pg_jiet_placed)
                    : "—";

                const pceVal = row.pce_placed !== null && row.pce_placed !== undefined
                    ? formatNumber(row.pce_placed)
                    : (row.selected_students !== null && row.selected_students !== undefined
                        ? formatNumber(row.selected_students)
                        : "—");

                const pietV = row.piet_placed !== null && row.piet_placed !== undefined ? row.piet_placed : "—";
                const puV = row.pu_placed !== null && row.pu_placed !== undefined ? row.pu_placed : "—";
                const jietV = row.jiet_placed !== null && row.jiet_placed !== undefined ? row.jiet_placed : "—";

                const pkgText = row.package_offered || row.average_package || "—";


                return `
                    <tr>

                        <td>
                            ${index + 1}
                        </td>

                        <td>
                            <strong>
                                ${escapeHtml(
                                    row.drive_name || "—"
                                )}
                            </strong>
                        </td>

                        <td>
                            ${escapeHtml(
                                row.company_name || "—"
                            )}
                        </td>

                        <td>
                            ${escapeHtml(
                                formatDate(
                                    row.drive_date
                                )
                            )}
                        </td>

                        <td>
                            ${pgJiet}
                        </td>

                        <td>
                            <strong>${pceVal}</strong>
                        </td>

                        <td>
                            ${pietV} / ${puV} / ${jietV}
                        </td>

                        <td>
                            ${escapeHtml(String(pkgText))}
                        </td>

                        <td>
                            ${statusBadge(
                                row.drive_status
                            )}
                        </td>

                    </tr>
                `;

            }).join("");
    }


    /* =====================================================
       LOADING
    ====================================================== */

    function setLoadingState() {

        const body =
            document.getElementById(
                "drivePerformanceBody"
            );


        if (body) {

            body.innerHTML = `
                <tr>
                    <td
                        colspan="9"
                        class="loading-row"
                    >
                        Loading analytics...
                    </td>
                </tr>
            `;
        }
    }


    function showErrorState(message) {

        const body =
            document.getElementById(
                "drivePerformanceBody"
            );


        if (body) {

            body.innerHTML = `
                <tr>
                    <td
                        colspan="9"
                        class="loading-row"
                    >
                        ${escapeHtml(message)}
                    </td>
                </tr>
            `;
        }
    }


    /* =====================================================
       HELPERS
    ====================================================== */

    function setText(id, value) {

        const element =
            document.getElementById(id);

        if (element) {
            element.textContent = value;
        }
    }


    function formatNumber(value) {

        return Number(
            value || 0
        ).toLocaleString("en-IN");
    }


    function number(value) {

        return Number(
            value || 0
        ).toFixed(1);
    }


    function formatDate(value) {

        if (!value) {
            return "-";
        }

        const date =
            new Date(value);

        if (Number.isNaN(date.getTime())) {
            return value;
        }

        return date.toLocaleDateString(
            "en-IN",
            {
                day: "2-digit",
                month: "short",
                year: "numeric"
            }
        );
    }


    function statusBadge(status) {

        const value =
            String(
                status || ""
            ).toLowerCase();


        let cls = "draft";

        if (value === "completed" || value === "held") {
            cls = "completed";
        }
        else if (value === "open" || value === "pending") {
            cls = "open";
        }
        else if (value === "closed" || value === "zero nomination") {
            cls = "closed";
        }
        else if (value === "cancelled" || value === "postponed") {
            cls = "cancelled";
        }


        return `
            <span class="status-pill ${cls}">
                ${escapeHtml(status || "-")}
            </span>
        `;
    }


    function emptyMessage(message) {

        return `
            <div
                style="
                    padding:25px 5px;
                    text-align:center;
                    color:var(--analytics-muted);
                    font-size:10px;
                "
            >
                ${escapeHtml(message)}
            </div>
        `;
    }


    function escapeHtml(value) {

        return String(
            value ?? ""
        )
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
    }


    function getCss(variable) {

        return getComputedStyle(
            document.documentElement
        )
        .getPropertyValue(variable)
        .trim();
    }


    function getGridColor() {

        return document.documentElement
            .classList
            .contains("light-mode")
                ? "rgba(20,30,50,.07)"
                : "rgba(160,170,200,.08)";
    }

});