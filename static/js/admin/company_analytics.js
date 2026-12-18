/* =========================================================
   CAMPUS ADMIN
   COMPANY ANALYTICS
========================================================= */

document.addEventListener("DOMContentLoaded", function () {

    let industryChart = null;
    let packageChart = null;
    let yearChart = null;

    let analyticsData = null;


    loadCompanyAnalytics();


    /* =====================================================
       EVENTS
    ===================================================== */

    document
        .getElementById("applyFiltersBtn")
        ?.addEventListener("click", function () {
            loadCompanyAnalytics();
        });


    document
        .getElementById("resetFiltersBtn")
        ?.addEventListener("click", function () {

            document.getElementById("sessionFilter").value = "";
            document.getElementById("companyFilter").value = "";
            document.getElementById("industryFilter").value = "";
            document.getElementById("yearFilter").value = "";
            document.getElementById("statusFilter").value = "";

            loadCompanyAnalytics();
        });


    document
        .getElementById("companyHiringLimit")
        ?.addEventListener("change", function () {

            if (analyticsData) {
                renderCompanyHiring(
                    analyticsData.company_hiring || []
                );
            }
        });


    /* =====================================================
       API
    ===================================================== */

    async function loadCompanyAnalytics() {

        showLoading();

        try {

            const params = new URLSearchParams();


            const session =
                document.getElementById("sessionFilter").value;

            const company =
                document.getElementById("companyFilter").value;

            const industry =
                document.getElementById("industryFilter").value;

            const year =
                document.getElementById("yearFilter").value;

            const status =
                document.getElementById("statusFilter").value;


            if (session)
                params.append("session_id", session);

            if (company)
                params.append("company_id", company);

            if (industry)
                params.append("industry", industry);

            if (year)
                params.append("year", year);

            if (status)
                params.append("status", status);


            const response = await fetch(
                `/api/admin/company-analytics?${params.toString()}`
            );


            const result = await response.json();


            if (!response.ok || !result.success) {
                throw new Error(
                    result.error ||
                    "Unable to load company analytics."
                );
            }


            analyticsData = result;


            populateFilters(result.filters || {});


            renderKPIs(result.kpis || {});

            renderCompanyHiring(
                result.company_hiring || []
            );

            renderIndustry(
                result.industry_wise || []
            );

            renderPackages(
                result.package_comparison || []
            );

            renderTopRecruiters(
                result.top_recruiters || []
            );

            renderYearParticipation(
                result.year_wise || []
            );

            renderSelectionRates(
                result.selection_rates || []
            );

            renderPerformance(
                result.company_performance || []
            );


        } catch (error) {

            console.error(
                "COMPANY ANALYTICS ERROR:",
                error
            );

            showError(error.message);
        }
    }


    /* =====================================================
       FILTERS
    ===================================================== */

    function populateFilters(filters) {

        populateSelect(
            "sessionFilter",
            filters.sessions || [],
            "session_id",
            "session_name",
            "All Sessions"
        );


        populateSelect(
            "companyFilter",
            filters.companies || [],
            "company_id",
            "company_name",
            "All Companies"
        );


        populateSelect(
            "industryFilter",
            filters.industries || [],
            "industry",
            "industry",
            "All Industries"
        );


        populateSelect(
            "yearFilter",
            filters.years || [],
            "year",
            "year",
            "All Years"
        );
    }


    function populateSelect(
        id,
        items,
        valueKey,
        labelKey,
        defaultText
    ) {

        const select =
            document.getElementById(id);

        if (!select) return;


        const current =
            select.value;


        select.innerHTML =
            `<option value="">${defaultText}</option>`;


        items.forEach(item => {

            const option =
                document.createElement("option");

            option.value =
                item[valueKey] ?? "";

            option.textContent =
                item[labelKey] ?? "";

            select.appendChild(option);
        });


        if (
            [...select.options]
                .some(
                    option =>
                        option.value === current
                )
        ) {
            select.value = current;
        }
    }


    /* =====================================================
       KPI
    ===================================================== */

    function renderKPIs(kpis) {

        setText(
            "totalCompanies",
            formatNumber(kpis.total_companies)
        );

        setText(
            "activeCompanies",
            formatNumber(kpis.active_companies)
        );

        setText(
            "totalDrives",
            formatNumber(kpis.total_drives)
        );

        setText(
            "totalSelected",
            formatNumber(kpis.total_selected)
        );

        setText(
            "averagePackage",
            kpis.average_package !== null && kpis.average_package !== undefined
                ? `${decimal(kpis.average_package)} LPA`
                : "—"
        );

        setText(
            "highestPackage",
            kpis.highest_package !== null && kpis.highest_package !== undefined
                ? `${decimal(kpis.highest_package)} LPA`
                : "—"
        );
    }


    /* =====================================================
       COMPANY HIRING
    ===================================================== */

    function renderCompanyHiring(rows) {

        const container =
            document.getElementById(
                "companyHiringList"
            );

        if (!container) return;


        const limit =
            Number(
                document.getElementById(
                    "companyHiringLimit"
                )?.value || 10
            );


        const data =
            rows.slice(0, limit);


        if (!data.length) {

            container.innerHTML =
                empty("No hiring data available.");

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

                const selected =
                    Number(
                        row.selected_students || 0
                    );


                const width =
                    (selected / max) * 100;


                return `
                    <div class="ca-list-row">

                        <div
                            class="ca-list-name"
                            title="${esc(
                                row.company_name
                            )}"
                        >
                            ${esc(
                                row.company_name
                            )}
                        </div>

                        <div class="ca-list-bar">

                            <div
                                class="ca-list-fill"
                                style="width:${width}%"
                            ></div>

                        </div>

                        <div class="ca-list-value">
                            ${formatNumber(selected)}
                        </div>

                    </div>
                `;

            }).join("");
    }


    /* =====================================================
       INDUSTRY
    ===================================================== */

    function renderIndustry(rows) {

        const ctx =
            document.getElementById(
                "industryChart"
            );

        if (!ctx) return;


        if (industryChart) {
            industryChart.destroy();
        }


        const labels =
            rows.map(
                row =>
                    row.industry || "Other"
            );


        const values =
            rows.map(
                row =>
                    Number(
                        row.selected_students || 0
                    )
            );


        const total =
            values.reduce(
                (a, b) => a + b,
                0
            );


        setText(
            "industryTotal",
            formatNumber(total)
        );


        industryChart =
            new Chart(ctx, {

                type: "doughnut",

                data: {

                    labels,

                    datasets: [{
                        data: values,

                        backgroundColor: [
                            "#7048ff",
                            "#3197ff",
                            "#19d98c",
                            "#ffbf3f",
                            "#f64ba7",
                            "#ff873f",
                            "#b47cff",
                            "#cbd1df"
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
                "industryLegend"
            );


        if (legend) {

            legend.innerHTML =
                rows.map(
                    (row, index) => {

                        const count =
                            Number(
                                row.selected_students || 0
                            );


                        const percentage =
                            total
                                ? (count / total) * 100
                                : 0;


                        return `
                            <div class="ca-legend-row">

                                <span
                                    class="ca-legend-dot"
                                    style="
                                        background:
                                        ${[
                                            "#7048ff",
                                            "#3197ff",
                                            "#19d98c",
                                            "#ffbf3f",
                                            "#f64ba7",
                                            "#ff873f",
                                            "#b47cff",
                                            "#cbd1df"
                                        ][index % 8]}
                                    "
                                ></span>

                                <span class="ca-legend-name">
                                    ${esc(
                                        row.industry ||
                                        "Other"
                                    )}
                                </span>

                                <span class="ca-legend-value">
                                    ${decimal(percentage)}%
                                </span>

                            </div>
                        `;

                    }
                ).join("");
        }
    }


    /* =====================================================
       PACKAGE COMPARISON
    ===================================================== */

    function renderPackages(rows) {

        const ctx =
            document.getElementById(
                "packageChart"
            );

        if (!ctx) return;


        if (packageChart) {
            packageChart.destroy();
        }


        const data =
            rows.slice(0, 8);


        packageChart =
            new Chart(ctx, {

                type: "bar",

                data: {

                    labels:
                        data.map(
                            row =>
                                row.company_name
                        ),

                    datasets: [{

                        label:
                            "Average Package",

                        data:
                            data.map(
                                row =>
                                    Number(
                                        row.average_package || 0
                                    )
                            ),

                        backgroundColor:
                            "rgba(105,71,255,.85)",

                        borderRadius: 4

                    }]
                },

                options: {

                    responsive: true,

                    maintainAspectRatio: false,

                    plugins: {

                        legend: {
                            display: false
                        }

                    },

                    scales: {

                        x: {

                            ticks: {
                                color:
                                    css("--ca-muted"),

                                font: {
                                    size: 8
                                }
                            },

                            grid: {
                                color:
                                    gridColor()
                            }
                        },

                        y: {

                            beginAtZero: true,

                            ticks: {
                                color:
                                    css("--ca-muted"),

                                font: {
                                    size: 8
                                },

                                callback:
                                    value =>
                                        value + " LPA"
                            },

                            grid: {
                                color:
                                    gridColor()
                            }
                        }
                    }
                }
            });
    }


    /* =====================================================
       TOP RECRUITERS
    ===================================================== */

    function renderTopRecruiters(rows) {

        const tbody =
            document.getElementById(
                "topRecruitersBody"
            );


        if (!tbody) return;


        if (!rows.length) {

            tbody.innerHTML = `
                <tr>
                    <td colspan="5"
                        class="ca-loading">
                        No recruiter data.
                    </td>
                </tr>
            `;

            return;
        }


        tbody.innerHTML =
            rows.slice(0, 5)
                .map(
                    (row, index) => `

                    <tr>

                        <td>
                            ${index + 1}
                        </td>

                        <td>
                            <strong>
                                ${esc(
                                    row.company_name
                                )}
                            </strong>
                        </td>

                        <td>
                            ${formatNumber(
                                row.selected_students
                            )}
                        </td>

                        <td>
                            ${formatNumber(
                                row.total_drives
                            )}
                        </td>

                        <td>
                            ${
                                row.average_package !== null && row.average_package !== undefined
                                    ? decimal(row.average_package) + " LPA"
                                    : "—"
                            }
                        </td>

                    </tr>
                `
                )
                .join("");
    }


    /* =====================================================
       YEAR PARTICIPATION
    ===================================================== */

    function renderYearParticipation(rows) {

        const ctx =
            document.getElementById(
                "yearParticipationChart"
            );

        if (!ctx) return;


        if (yearChart) {
            yearChart.destroy();
        }


        yearChart =
            new Chart(ctx, {

                type: "bar",

                data: {

                    labels:
                        rows.map(
                            row => row.year
                        ),

                    datasets: [

                        {
                            label:
                                "Companies",

                            data:
                                rows.map(
                                    row =>
                                        Number(
                                            row.companies_count || 0
                                        )
                                ),

                            backgroundColor:
                                "rgba(105,71,255,.82)",

                            borderRadius: 3,

                            yAxisID: "y"
                        },

                        {
                            label:
                                "Drives",

                            type: "line",

                            data:
                                rows.map(
                                    row =>
                                        Number(
                                            row.drives_count || 0
                                        )
                                ),

                            borderColor:
                                "#ffffff",

                            backgroundColor:
                                "#ffffff",

                            borderWidth: 2,

                            pointRadius: 3,

                            tension: .35,

                            yAxisID: "y1"
                        }

                    ]
                },

                options: {

                    responsive: true,

                    maintainAspectRatio: false,

                    plugins: {

                        legend: {

                            labels: {

                                color:
                                    css("--ca-text"),

                                font: {
                                    size: 9
                                }
                            }
                        }
                    },

                    scales: {

                        x: {

                            ticks: {
                                color:
                                    css("--ca-muted"),

                                font: {
                                    size: 8
                                }
                            },

                            grid: {
                                color:
                                    gridColor()
                            }
                        },

                        y: {

                            beginAtZero: true,

                            ticks: {
                                color:
                                    css("--ca-muted"),

                                font: {
                                    size: 8
                                }
                            },

                            grid: {
                                color:
                                    gridColor()
                            }
                        },

                        y1: {

                            beginAtZero: true,

                            position: "right",

                            ticks: {
                                color:
                                    css("--ca-muted"),

                                font: {
                                    size: 8
                                }
                            },

                            grid: {
                                drawOnChartArea: false
                            }
                        }
                    }
                }
            });
    }


    /* =====================================================
       SELECTION RATE
    ===================================================== */

    function renderSelectionRates(rows) {

        const container =
            document.getElementById(
                "selectionRateList"
            );


        if (!container) return;


        const data =
            rows.slice(0, 8);


        if (!data.length) {

            container.innerHTML =
                empty(
                    "No selection rate data."
                );

            return;
        }


        const max =
            100;


        container.innerHTML =
            data.map(row => {

                const rate =
                    Number(
                        row.selection_rate || 0
                    );


                return `
                    <div class="ca-list-row">

                        <div
                            class="ca-list-name"
                            title="${esc(
                                row.company_name
                            )}"
                        >
                            ${esc(
                                row.company_name
                            )}
                        </div>

                        <div class="ca-list-bar">

                            <div
                                class="ca-list-fill"
                                style="width:${Math.min(
                                    rate,
                                    max
                                )}%"
                            ></div>

                        </div>

                        <div class="ca-list-value">
                            ${decimal(rate)}%
                        </div>

                    </div>
                `;

            }).join("");
    }


    /* =====================================================
       PERFORMANCE
    ===================================================== */

    function renderPerformance(rows) {

        const tbody =
            document.getElementById(
                "performanceBody"
            );


        if (!tbody) return;


        if (!rows.length) {

            tbody.innerHTML = `
                <tr>
                    <td colspan="10"
                        class="ca-loading">
                        No company performance data.
                    </td>
                </tr>
            `;

            return;
        }


        tbody.innerHTML =
            rows.map(
                (row, index) => {

                    const heldDrives = Number(row.held_drives ?? 0);
                    const totalEntries = Number(row.total_drives ?? 0);
                    const selected = Number(row.selected_students ?? 0);
                    const avgText = row.average_package !== null && row.average_package !== undefined
                        ? `${decimal(row.average_package)} LPA`
                        : "—";
                    const highText = row.highest_package !== null && row.highest_package !== undefined
                        ? `${decimal(row.highest_package)} LPA`
                        : "—";
                    const pceShare = rows.reduce((s, r) => s + Number(r.selected_students || 0), 0);
                    const rate = pceShare ? (selected / pceShare) * 100 : 0;


                    return `
                        <tr>

                            <td>
                                ${index + 1}
                            </td>

                            <td>
                                <strong>
                                    ${esc(
                                        row.company_name
                                    )}
                                </strong>
                            </td>

                            <td>
                                ${esc(
                                    row.industry ||
                                    "—"
                                )}
                            </td>

                            <td>
                                ${formatNumber(
                                    totalEntries
                                )}
                            </td>

                            <td>
                                ${formatNumber(
                                    heldDrives
                                )}
                            </td>

                            <td>
                                ${formatNumber(
                                    selected
                                )}
                            </td>

                            <td>
                                ${decimal(rate)}%
                            </td>

                            <td>
                                ${avgText}
                            </td>

                            <td>
                                ${highText}
                            </td>

                            <td>
                                ${statusBadge(
                                    row.status
                                )}
                            </td>

                        </tr>
                    `;
                }
            ).join("");
    }


    /* =====================================================
       STATES
    ===================================================== */

    function showLoading() {

        const tbody =
            document.getElementById(
                "performanceBody"
            );

        if (tbody) {

            tbody.innerHTML = `
                <tr>
                    <td colspan="10"
                        class="ca-loading">
                        Loading company analytics...
                    </td>
                </tr>
            `;
        }
    }


    function showError(message) {

        const tbody =
            document.getElementById(
                "performanceBody"
            );

        if (tbody) {

            tbody.innerHTML = `
                <tr>
                    <td colspan="10"
                        class="ca-loading">
                        ${esc(message)}
                    </td>
                </tr>
            `;
        }
    }


    /* =====================================================
       HELPERS
    ===================================================== */

    function setText(id, value) {

        const el =
            document.getElementById(id);

        if (el) {
            el.textContent = value;
        }
    }


    function formatNumber(value) {

        return Number(
            value || 0
        ).toLocaleString("en-IN");
    }


    function decimal(value) {

        return Number(
            value || 0
        ).toFixed(1);
    }


    function esc(value) {

        return String(
            value ?? ""
        )
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
    }


    function css(variable) {

        return getComputedStyle(
            document.documentElement
        )
        .getPropertyValue(variable)
        .trim();
    }


    function gridColor() {

        return document.documentElement
            .classList
            .contains("light-mode")
                ? "rgba(20,30,50,.07)"
                : "rgba(160,170,200,.08)";
    }


    function empty(message) {

        return `
            <div style="
                padding:25px 5px;
                text-align:center;
                color:var(--ca-muted);
                font-size:10px;
            ">
                ${esc(message)}
            </div>
        `;
    }


    function statusBadge(status) {

        const value =
            String(
                status || ""
            ).toLowerCase();

        let cls = value;
        if (value === "held") cls = "active";
        else if (value === "zero nomination") cls = "inactive";


        return `
            <span class="ca-status ${cls}">
                ${esc(status || "—")}
            </span>
        `;
    }

});