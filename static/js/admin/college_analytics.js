/* =========================================================
   CAMPUS ADMIN
   COLLEGE ANALYTICS
========================================================= */

document.addEventListener("DOMContentLoaded", function () {

    let campusPlacementChart = null;
    let campusApplicationsChart = null;
    let yearTrendChart = null;
    let packageCampusChart = null;

    let analyticsData = null;


    loadCollegeAnalytics();


    /* =====================================================
       EVENTS
    ===================================================== */

    document
        .getElementById("applyFiltersBtn")
        ?.addEventListener("click", function () {

            loadCollegeAnalytics();

        });


    document
        .getElementById("resetFiltersBtn")
        ?.addEventListener("click", function () {

            document.getElementById(
                "sessionFilter"
            ).value = "";

            document.getElementById(
                "campusFilter"
            ).value = "";

            document.getElementById(
                "branchFilter"
            ).value = "";

            document.getElementById(
                "yearFilter"
            ).value = "";

            document.getElementById(
                "statusFilter"
            ).value = "";

            loadCollegeAnalytics();

        });


    document
        .getElementById("branchLimit")
        ?.addEventListener("change", function () {

            if (analyticsData) {

                renderBranchPerformance(
                    analyticsData.branch_wise || []
                );

            }

        });


    /* =====================================================
       LOAD
    ===================================================== */

    async function loadCollegeAnalytics() {

        showLoading();

        try {

            const params =
                new URLSearchParams();


            const session =
                document.getElementById(
                    "sessionFilter"
                ).value;


            const campus =
                document.getElementById(
                    "campusFilter"
                ).value;


            const branch =
                document.getElementById(
                    "branchFilter"
                ).value;


            const year =
                document.getElementById(
                    "yearFilter"
                ).value;


            const status =
                document.getElementById(
                    "statusFilter"
                ).value;


            if (session)
                params.append(
                    "session_id",
                    session
                );


            if (campus)
                params.append(
                    "campus_id",
                    campus
                );


            if (branch)
                params.append(
                    "branch_id",
                    branch
                );


            if (year)
                params.append(
                    "year",
                    year
                );


            if (status)
                params.append(
                    "status",
                    status
                );


            const response =
                await fetch(
                    `/api/admin/college-analytics?${params.toString()}`,
                    {
                        headers: {
                            "Accept":
                                "application/json"
                        }
                    }
                );


            const result =
                await response.json();


            if (
                !response.ok ||
                !result.success
            ) {

                throw new Error(
                    result.error ||
                    "Unable to load college analytics."
                );

            }


            analyticsData = result;


            populateFilters(
                result.filters || {}
            );


            renderKPIs(
                result.kpis || {}
            );


            renderCampusPlacement(
                result.campus_wise || []
            );


            renderCampusApplications(
                result.campus_wise || []
            );


            renderBranchPerformance(
                result.branch_wise || []
            );


            renderYearTrend(
                result.year_wise || []
            );


            renderPackageCampus(
                result.campus_wise || []
            );


            renderTopBranches(
                result.top_branches || []
            );


            renderCampusPerformance(
                result.campus_performance || []
            );


        } catch (error) {

            console.error(
                "COLLEGE ANALYTICS ERROR:",
                error
            );

            showError(
                error.message
            );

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
            "campusFilter",
            filters.campuses || [],
            "campus_id",
            "campus_name",
            "All Campuses"
        );


        populateSelect(
            "branchFilter",
            filters.branches || [],
            "branch_id",
            "branch_name",
            "All Branches"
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


        if (!select)
            return;


        const current =
            select.value;


        select.innerHTML =
            `<option value="">
                ${defaultText}
            </option>`;


        items.forEach(item => {

            const option =
                document.createElement(
                    "option"
                );


            option.value =
                item[valueKey] ?? "";


            option.textContent =
                item[labelKey] ?? "";


            select.appendChild(
                option
            );

        });


        if (
            [...select.options]
                .some(
                    option =>
                        option.value === current
                )
        ) {

            select.value =
                current;

        }

    }


    /* =====================================================
       KPI
    ===================================================== */

    function renderKPIs(kpis) {

        setText(
            "totalColleges",
            formatNumber(
                kpis.total_colleges
            )
        );


        setText(
            "activeCampuses",
            formatNumber(
                kpis.active_campuses
            )
        );


        setText(
            "totalStudents",
            kpis.total_students !== null && kpis.total_students !== undefined
                ? formatNumber(kpis.total_students)
                : "—"
        );


        setText(
            "placedStudents",
            kpis.placed_students !== null && kpis.placed_students !== undefined
                ? formatNumber(kpis.placed_students)
                : "—"
        );


        setText(
            "placementRate",
            kpis.placement_rate !== null && kpis.placement_rate !== undefined
                ? decimal(kpis.placement_rate) + "%"
                : "—"
        );


        setText(
            "averagePackage",
            kpis.average_package !== null && kpis.average_package !== undefined
                ? decimal(kpis.average_package) + " LPA"
                : "—"
        );

    }


    /* =====================================================
       CAMPUS PLACEMENT
    ===================================================== */

    function renderCampusPlacement(rows) {

        const ctx =
            document.getElementById(
                "campusPlacementChart"
            );


        if (!ctx)
            return;


        if (campusPlacementChart)
            campusPlacementChart.destroy();


        const labels =
            rows.map(
                row =>
                    row.campus_name
            );


        const placed =
            rows.map(
                row =>
                    Number(
                        row.placed_students || 0
                    )
            );


        const rates =
            rows.map(
                row =>
                    Number(
                        row.placement_rate || 0
                    )
            );


        campusPlacementChart =
            new Chart(ctx, {

                type: "bar",

                data: {

                    labels: labels,

                    datasets: [

                        {
                            label:
                                "Students Placed",

                            data: placed,

                            backgroundColor:
                                "rgba(105,71,255,.82)",

                            borderRadius: 4,

                            yAxisID: "y"

                        },

                        {
                            label:
                                "Placement Rate",

                            type: "line",

                            data: rates,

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


                options: chartOptions(
                    true
                )

            });

    }


    /* =====================================================
       CAMPUS APPLICATIONS
    ===================================================== */

    function renderCampusApplications(rows) {

        const ctx =
            document.getElementById(
                "campusApplicationsChart"
            );


        if (!ctx)
            return;


        if (campusApplicationsChart)
            campusApplicationsChart.destroy();


        campusApplicationsChart =
            new Chart(ctx, {

                type: "bar",

                data: {

                    labels:
                        rows.map(
                            row =>
                                row.campus_name
                        ),

                    datasets: [{

                        label:
                            "Tracker Selections",

                        data:
                            rows.map(
                                row =>
                                    Number(
                                        row.tracker_selections ?? row.selected ?? 0
                                    )
                            ),

                        backgroundColor:
                            "rgba(49,151,255,.82)",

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

                        x: axisX(),

                        y: axisY()

                    }

                }

            });

    }


    /* =====================================================
       BRANCH PERFORMANCE
    ===================================================== */

    function renderBranchPerformance(rows) {

        const container =
            document.getElementById(
                "branchPerformance"
            );


        if (!container)
            return;


        const limit =
            Number(
                document.getElementById(
                    "branchLimit"
                )?.value || 8
            );


        const data =
            rows.slice(0, limit);


        if (!data.length) {

            container.innerHTML =
                empty(
                    "No branch data available."
                );

            return;

        }


        container.innerHTML =
            data.map(
                row => {

                    const rate =
                        Number(
                            row.placement_rate || 0
                        );


                    return `

                        <div class="branch-row">

                            <div
                                class="branch-name"
                                title="${esc(
                                    row.branch_name
                                )}"
                            >
                                ${esc(
                                    row.branch_name
                                )}
                            </div>

                            <div class="branch-bar">

                                <div
                                    class="branch-fill"
                                    style="
                                        width:${Math.min(
                                            rate,
                                            100
                                        )}%
                                    "
                                ></div>

                            </div>

                            <div class="branch-rate">
                                ${decimal(rate)}%
                            </div>

                        </div>

                    `;

                }
            ).join("");

    }


    /* =====================================================
       YEAR TREND
    ===================================================== */

    function renderYearTrend(rows) {

        const ctx =
            document.getElementById(
                "yearTrendChart"
            );


        if (!ctx)
            return;


        if (yearTrendChart)
            yearTrendChart.destroy();


        yearTrendChart =
            new Chart(ctx, {

                type: "bar",

                data: {

                    labels:
                        rows.map(
                            row =>
                                row.year
                        ),

                    datasets: [

                        {
                            label:
                                "Students Placed",

                            data:
                                rows.map(
                                    row =>
                                        Number(
                                            row.placed_students || 0
                                        )
                                ),

                            backgroundColor:
                                "rgba(105,71,255,.82)",

                            borderRadius: 4,

                            yAxisID: "y"

                        },

                        {
                            label:
                                "Placement Rate",

                            type: "line",

                            data:
                                rows.map(
                                    row =>
                                        Number(
                                            row.placement_rate || 0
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


                options:
                    chartOptions(true)

            });

    }


    /* =====================================================
       PACKAGE COMPARISON
    ===================================================== */

    function renderPackageCampus(rows) {

        const ctx =
            document.getElementById(
                "packageCampusChart"
            );


        if (!ctx)
            return;


        if (packageCampusChart)
            packageCampusChart.destroy();


        packageCampusChart =
            new Chart(ctx, {

                type: "bar",

                data: {

                    labels:
                        rows.map(
                            row =>
                                row.campus_name
                        ),

                    datasets: [

                        {
                            label:
                                "Average Package",

                            data:
                                rows.map(
                                    row =>
                                        Number(
                                            row.average_package || 0
                                        )
                                ),

                            backgroundColor:
                                "rgba(105,71,255,.82)",

                            borderRadius: 4

                        },

                        {
                            label:
                                "Highest Package",

                            data:
                                rows.map(
                                    row =>
                                        Number(
                                            row.highest_package || 0
                                        )
                                ),

                            backgroundColor:
                                "rgba(25,205,221,.82)",

                            borderRadius: 4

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
                                    css(
                                        "--college-text"
                                    ),

                                font: {
                                    size: 9
                                }

                            }

                        }

                    },

                    scales: {

                        x: axisX(),

                        y: {

                            beginAtZero: true,

                            ticks: {

                                color:
                                    css(
                                        "--college-muted"
                                    ),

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
       TOP BRANCHES
    ===================================================== */

    function renderTopBranches(rows) {

        const tbody =
            document.getElementById(
                "topBranchesBody"
            );


        if (!tbody)
            return;


        if (!rows.length) {

            tbody.innerHTML = `

                <tr>

                    <td
                        colspan="4"
                        class="loading"
                    >
                        No branch data.
                    </td>

                </tr>

            `;

            return;

        }


        tbody.innerHTML =
            rows.slice(0, 5)
                .map(
                    (row,index) => `

                    <tr>

                        <td>
                            ${index + 1}
                        </td>

                        <td>
                            <strong>
                                ${esc(
                                    row.branch_name
                                )}
                            </strong>
                        </td>

                        <td>
                            ${formatNumber(
                                row.placed_students
                            )}
                        </td>

                        <td>
                            ${decimal(
                                row.placement_rate
                            )}%
                        </td>

                    </tr>

                `
                )
                .join("");

    }


    /* =====================================================
       CAMPUS PERFORMANCE
    ===================================================== */

    function renderCampusPerformance(rows) {

        const tbody =
            document.getElementById(
                "campusPerformanceBody"
            );


        if (!tbody)
            return;


        if (!rows.length) {

            tbody.innerHTML = `

                <tr>

                    <td
                        colspan="9"
                        class="loading"
                    >
                        No campus performance data.
                    </td>

                </tr>

            `;

            return;

        }


        tbody.innerHTML =
            rows.map(
                (row,index) => `

                    <tr>

                        <td>
                            ${index + 1}
                        </td>

                        <td>
                            <strong>
                                ${esc(
                                    row.campus_name
                                )}
                            </strong>
                        </td>

                        <td>
                            ${
                                row.total_students !== null && row.total_students !== undefined
                                    ? formatNumber(row.total_students)
                                    : "—"
                            }
                        </td>

                        <td>
                            ${formatNumber(
                                row.placed_students
                            )}
                        </td>

                        <td>
                            ${
                                row.placement_rate !== null && row.placement_rate !== undefined
                                    ? decimal(row.placement_rate) + "%"
                                    : "—"
                            }
                        </td>

                        <td>
                            ${
                                row.average_package !== null && row.average_package !== undefined
                                    ? decimal(row.average_package) + " LPA"
                                    : "—"
                            }
                        </td>

                        <td>
                            ${
                                row.highest_package !== null && row.highest_package !== undefined
                                    ? decimal(row.highest_package) + " LPA"
                                    : "—"
                            }
                        </td>

                        <td>
                            ${formatNumber(
                                row.active_drives
                            )}
                        </td>

                        <td>
                            ${statusBadge(
                                row.status
                            )}
                        </td>

                    </tr>

                `
            )
            .join("");

    }


    /* =====================================================
       CHART HELPERS
    ===================================================== */

    function chartOptions(dualAxis) {

        return {

            responsive: true,

            maintainAspectRatio: false,

            plugins: {

                legend: {

                    labels: {

                        color:
                            css(
                                "--college-text"
                            ),

                        font: {
                            size: 9
                        }

                    }

                }

            },

            scales: {

                x: axisX(),

                y: axisY(),

                ...(dualAxis ? {

                    y1: {

                        beginAtZero: true,

                        position: "right",

                        max: 100,

                        ticks: {

                            color:
                                css(
                                    "--college-muted"
                                ),

                            font: {
                                size: 8
                            },

                            callback:
                                value =>
                                    value + "%"

                        },

                        grid: {
                            drawOnChartArea:
                                false
                        }

                    }

                } : {})

            }

        };

    }


    function axisX() {

        return {

            ticks: {

                color:
                    css(
                        "--college-muted"
                    ),

                font: {
                    size: 8
                }

            },

            grid: {
                color:
                    gridColor()
            }

        };

    }


    function axisY() {

        return {

            beginAtZero: true,

            ticks: {

                color:
                    css(
                        "--college-muted"
                    ),

                font: {
                    size: 8
                }

            },

            grid: {
                color:
                    gridColor()
            }

        };

    }


    function gridColor() {

        return document.documentElement
            .classList
            .contains("light-mode")

            ? "rgba(20,30,50,.07)"

            : "rgba(160,170,200,.08)";

    }


    /* =====================================================
       STATES
    ===================================================== */

    function showLoading() {

        const tbody =
            document.getElementById(
                "campusPerformanceBody"
            );


        if (tbody) {

            tbody.innerHTML = `

                <tr>

                    <td
                        colspan="9"
                        class="loading"
                    >
                        Loading college analytics...
                    </td>

                </tr>

            `;

        }

    }


    function showError(message) {

        const tbody =
            document.getElementById(
                "campusPerformanceBody"
            );


        if (tbody) {

            tbody.innerHTML = `

                <tr>

                    <td
                        colspan="9"
                        class="loading"
                    >
                        ${esc(message)}
                    </td>

                </tr>

            `;

        }

    }


    /* =====================================================
       UTILITIES
    ===================================================== */

    function setText(id,value) {

        const element =
            document.getElementById(id);


        if (element) {

            element.textContent =
                value;

        }

    }


    function formatNumber(value) {

        return Number(
            value || 0
        ).toLocaleString(
            "en-IN"
        );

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
        .replaceAll(
            "&",
            "&amp;"
        )
        .replaceAll(
            "<",
            "&lt;"
        )
        .replaceAll(
            ">",
            "&gt;"
        )
        .replaceAll(
            '"',
            "&quot;"
        )
        .replaceAll(
            "'",
            "&#039;"
        );

    }


    function css(variable) {

        return getComputedStyle(
            document.documentElement
        )
        .getPropertyValue(
            variable
        )
        .trim();

    }


    function empty(message) {

        return `

            <div style="
                padding:25px 5px;
                text-align:center;
                color:var(--college-muted);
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


        return `

            <span
                class="campus-status ${value}"
            >
                ${esc(
                    status || "-"
                )}
            </span>

        `;

    }

});