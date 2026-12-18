/* =========================================================
   CAMPUS ADMIN PORTAL
   ADMIN DASHBOARD JS
========================================================= */

document.addEventListener("DOMContentLoaded", function () {

    initializeDashboard();

});


/* =========================================================
   MAIN INITIALIZATION
========================================================= */

function initializeDashboard() {

    initializeDashboardClock();

    initializeYearFilter();

    initializeDashboardCharts();

    initializeDashboardActions();

    initializeThemeObserver();

    loadDashboardData();

}


/* =========================================================
   1. DASHBOARD CLOCK
========================================================= */

function initializeDashboardClock() {

    const clock =
        document.getElementById("dashboardClock");

    if (!clock) return;


    function updateClock() {

        const now = new Date();

        clock.textContent =
            now.toLocaleDateString(
                "en-IN",
                {
                    weekday: "short",
                    day: "2-digit",
                    month: "short",
                    year: "numeric"
                }
            );

    }


    updateClock();

    setInterval(
        updateClock,
        60000
    );

}


/* =========================================================
   2. YEAR FILTER
========================================================= */

function initializeYearFilter() {

    const yearFilter =
        document.getElementById(
            "dashboardYearFilter"
        );

    if (!yearFilter) return;


    yearFilter.addEventListener(
        "change",
        function () {

            const selectedYear =
                yearFilter.value;

            loadDashboardData(
                selectedYear
            );

        }
    );

}


/* =========================================================
   3. INITIALIZE CHARTS
========================================================= */

function initializeDashboardCharts() {

    /*
        Chart.js is loaded in dashboard.html.

        We intentionally do NOT create empty charts here.
        Charts are created after real API data arrives.
    */

    if (
        typeof Chart === "undefined"
    ) {

        console.warn(
            "Chart.js is not loaded."
        );

    }

}


/* =========================================================
   4. LOAD DASHBOARD DATA
========================================================= */

async function loadDashboardData(
    selectedYear = ""
) {

    try {

        setDashboardLoadingState(true);


        let url =
            "/api/admin/dashboard";


        if (selectedYear) {

            url +=
                "?year=" +
                encodeURIComponent(
                    selectedYear
                );

        }


        const response =
            await fetch(
                url,
                {
                    method: "GET",

                    headers: {
                        "Accept":
                            "application/json"
                    },

                    credentials: "same-origin"
                }
            );


        if (!response.ok) {

            throw new Error(
                "Dashboard API returned HTTP " +
                response.status
            );

        }


        const result =
            await response.json();


        if (
            !result ||
            result.success !== true
        ) {

            throw new Error(
                result?.message ||
                "Dashboard data could not be loaded."
            );

        }


        const data =
            result.data || {};


        /*
            Update all dashboard sections
        */

        updateDashboardStats(data);

        populateYearFilter(data);

        updateYearWiseData(data);

        updatePlacementStatusData(data);

        updateRecentDrives(data);

        updateTopCompanies(data);


        showDashboardError(false);


    } catch (error) {

        console.error(
            "ADMIN DASHBOARD ERROR:",
            error
        );


        /*
            Keep dashboard usable even if API fails.
        */

        showDashboardError(true);

    } finally {

        setDashboardLoadingState(false);

    }

}


/* =========================================================
   5. DASHBOARD LOADING STATE
========================================================= */

function setDashboardLoadingState(
    loading
) {

    const refreshButton =
        document.getElementById(
            "dashboardRefreshBtn"
        );


    if (!refreshButton) return;


    if (loading) {

        refreshButton.classList.add(
            "loading"
        );

        refreshButton.disabled = true;

    } else {

        refreshButton.classList.remove(
            "loading"
        );

        refreshButton.disabled = false;

    }

}


/* =========================================================
   6. UPDATE STATISTICS
========================================================= */

function updateDashboardStats(data) {

    const totalStudents =
        getNumber(
            data,
            [
                "total_students",
                "students_count",
                "student_count"
            ]
        );


    const placedStudents =
        getNumber(
            data,
            [
                "placed_students",
                "total_placed_students",
                "placements_count",
                "total_placements"
            ]
        );


    const totalCompanies =
        getNumber(
            data,
            [
                "total_companies",
                "companies_count",
                "company_count"
            ]
        );


    const totalDrives =
        getNumber(
            data,
            [
                "total_drives",
                "placement_drives",
                "drives_count"
            ]
        );


    /*
        Main cards
    */

    setElementValue(
        [
            "totalStudents"
        ],
        totalStudents
    );


    setElementValue(
        [
            "placedStudents"
        ],
        placedStudents
    );


    setElementValue(
        [
            "totalCompanies"
        ],
        totalCompanies
    );


    setElementValue(
        [
            "totalDrives"
        ],
        totalDrives
    );

    setElementValue(["offCampusStudents"], getNumber(data, ["off_campus_students"]));
    setElementValue(["nocIssued"], getNumber(data, ["noc_issued"]));
    setElementValue(["prePlacedStudents"], getNumber(data, ["pre_placed_students"]));
    setElementValue(["studentStartups"], getNumber(data, ["student_startups"]));


    /*
        Placement percentage
    */

    const percentage =
        totalStudents > 0
            ? (
                placedStudents /
                totalStudents
            ) * 100
            : 0;


    setElementValue(
        [
            "placementPercentage"
        ],
        percentage.toFixed(1) + "%"
    );

}


/* =========================================================
   GENERIC NUMBER FINDER
========================================================= */

function getNumber(
    data,
    keys
) {

    if (!data) return 0;


    for (
        const key of keys
    ) {

        if (
            data[key] !== undefined &&
            data[key] !== null &&
            data[key] !== ""
        ) {

            const value =
                Number(data[key]);


            if (
                !Number.isNaN(value)
            ) {

                return value;

            }

        }

    }


    return 0;

}


/* =========================================================
   GENERIC ELEMENT VALUE
========================================================= */

function setElementValue(
    ids,
    value
) {

    for (
        const id of ids
    ) {

        const element =
            document.getElementById(id);


        if (element) {

            element.textContent =
                formatNumber(value);

            return;

        }

    }

}


/* =========================================================
   NUMBER FORMAT
========================================================= */

function formatNumber(value) {

    if (
        typeof value === "string" &&
        value.includes("%")
    ) {

        return value;

    }


    const number =
        Number(value);


    if (
        Number.isNaN(number)
    ) {

        return value ?? "0";

    }


    return number.toLocaleString(
        "en-IN"
    );

}


/* =========================================================
   7. POPULATE YEAR FILTER
========================================================= */

function populateYearFilter(data) {

    const filter =
        document.getElementById(
            "dashboardYearFilter"
        );


    if (!filter) return;


    const yearData =
        data.year_wise ||
        data.yearWise ||
        data.yearly_placements ||
        data.year_wise_placements;


    if (!yearData) return;


    let years = [];


    /*
        Array format
    */

    if (
        Array.isArray(yearData)
    ) {

        years =
            yearData
                .map(function (item) {

                    return (
                        item.year ||
                        item.placement_year ||
                        item.session ||
                        item.label
                    );

                })
                .filter(Boolean);

    }


    /*
        Object format
    */

    else if (
        typeof yearData === "object"
    ) {

        years =
            Object.keys(yearData);

    }


    /*
        Remove duplicates
    */

    years =
        [...new Set(
            years.map(
                year => String(year)
            )
        )];


    /*
        Sort newest first
    */

    years.sort(
        function (a, b) {

            return (
                Number(b) -
                Number(a)
            );

        }
    );


    /*
        Current selected value
    */

    const currentValue =
        filter.value;


    filter.innerHTML = "";


    /*
        All Years
    */

    const allOption =
        document.createElement(
            "option"
        );

    allOption.value = "";

    allOption.textContent =
        "All Years";

    filter.appendChild(
        allOption
    );


    /*
        Years
    */

    years.forEach(
        function (year) {

            const option =
                document.createElement(
                    "option"
                );

            option.value =
                year;

            option.textContent =
                year;

            filter.appendChild(
                option
            );

        }
    );


    /*
        Restore selected value
    */

    if (
        currentValue &&
        years.includes(
            String(currentValue)
        )
    ) {

        filter.value =
            currentValue;

    }

}


/* =========================================================
   8. YEAR-WISE PLACEMENT CHART
========================================================= */

let yearWiseChart = null;


function initializeYearWiseChart(
    labels = [],
    values = []
) {

    const canvas =
        document.getElementById(
            "yearWisePlacementChart"
        );


    if (!canvas) return;


    if (
        typeof Chart === "undefined"
    ) {

        console.warn(
            "Chart.js is not loaded."
        );

        return;

    }


    const emptyState =
        document.getElementById(
            "placementChartEmpty"
        );


    /*
        No data
    */

    if (
        labels.length === 0
    ) {

        if (yearWiseChart) {

            yearWiseChart.destroy();

            yearWiseChart = null;

        }


        if (emptyState) {
            emptyState.style.display =
                "flex";
        }

        return;

    }


    if (emptyState) {
        emptyState.style.display =
            "none";
    }


    const ctx =
        canvas.getContext(
            "2d"
        );


    if (yearWiseChart) {

        yearWiseChart.destroy();

    }


    yearWiseChart =
        new Chart(
            ctx,
            {

                type: "bar",


                data: {

                    labels: labels,

                    datasets: [

                        {

                            label:
                                "Placed Students",

                            data: values,

                            borderWidth: 0,

                            borderRadius: 7,

                            maxBarThickness: 42

                        }

                    ]

                },


                options: {

                    responsive: true,

                    maintainAspectRatio: false,


                    interaction: {

                        intersect: false,

                        mode: "index"

                    },


                    plugins: {

                        legend: {

                            display: false

                        },


                        tooltip: {

                            displayColors: false,


                            callbacks: {

                                label:
                                    function (
                                        context
                                    ) {

                                        return (
                                            "Placed: " +
                                            formatNumber(
                                                context.raw
                                            )
                                        );

                                    }

                            }

                        }

                    },


                    scales: {

                        x: {

                            grid: {

                                display: false

                            },


                            ticks: {

                                color:
                                    getChartTextColor()

                            }

                        },


                        y: {

                            beginAtZero: true,


                            ticks: {

                                precision: 0,

                                color:
                                    getChartTextColor()

                            },


                            grid: {

                                color:
                                    getChartGridColor()

                            }

                        }

                    }

                }

            }
        );

}


/* =========================================================
   UPDATE YEAR-WISE DATA
========================================================= */

function updateYearWiseData(data) {

    const chartData =
        data.year_wise ||
        data.yearWise ||
        data.yearly_placements ||
        data.year_wise_placements;


    if (!chartData) {

        initializeYearWiseChart(
            [],
            []
        );

        return;

    }


    const labels = [];

    const values = [];


    /*
        Array response
    */

    if (
        Array.isArray(chartData)
    ) {

        chartData.forEach(
            function (item) {

                const year =
                    item.year ||
                    item.placement_year ||
                    item.session ||
                    item.label;


                if (!year) return;


                labels.push(
                    String(year)
                );


                values.push(
                    Number(
                        item.placed_students ??
                        item.placed ??
                        item.count ??
                        0
                    )
                );

            }
        );

    }


    /*
        Object response
    */

    else if (
        typeof chartData === "object"
    ) {

        Object.keys(chartData)
            .forEach(
                function (year) {

                    labels.push(
                        String(year)
                    );


                    const value =
                        chartData[year];


                    if (
                        typeof value ===
                        "object"
                    ) {

                        values.push(
                            Number(
                                value.placed_students ??
                                value.placed ??
                                value.count ??
                                0
                            )
                        );

                    } else {

                        values.push(
                            Number(
                                value || 0
                            )
                        );

                    }

                }
            );

    }


    initializeYearWiseChart(
        labels,
        values
    );

}


/* =========================================================
   9. PLACEMENT STATUS DONUT
========================================================= */

let placementStatusChart = null;


function initializePlacementStatusChart(
    labels = [],
    values = []
) {

    const canvas =
        document.getElementById(
            "placementStatusChart"
        );


    if (!canvas) return;


    if (
        typeof Chart === "undefined"
    ) {

        console.warn(
            "Chart.js is not loaded."
        );

        return;

    }


    const total =
        values.reduce(
            function (
                sum,
                value
            ) {

                return (
                    sum +
                    Number(value || 0)
                );

            },
            0
        );


    /*
        If there is no data,
        don't render a misleading donut.
    */

    if (
        total === 0
    ) {

        if (placementStatusChart) {

            placementStatusChart.destroy();

            placementStatusChart = null;

        }

        updatePlacementStatusCenter(
            0
        );

        return;

    }


    const ctx =
        canvas.getContext(
            "2d"
        );


    if (placementStatusChart) {

        placementStatusChart.destroy();

    }


    placementStatusChart =
        new Chart(
            ctx,
            {

                type: "doughnut",


                data: {

                    labels: labels,

                    datasets: [

                        {

                            data: values,

                            borderWidth: 0,

                            hoverOffset: 5

                        }

                    ]

                },


                options: {

                    responsive: true,

                    maintainAspectRatio: false,

                    cutout: "68%",


                    plugins: {

                        legend: {

                            display: false

                        },


                        tooltip: {

                            callbacks: {

                                label:
                                    function (
                                        context
                                    ) {

                                        return (
                                            context.label +
                                            ": " +
                                            formatNumber(
                                                context.raw
                                            )
                                        );

                                    }

                            }

                        }

                    }

                }

            }
        );


    updatePlacementStatusCenter(
        total
    );

}


/* =========================================================
   UPDATE PLACEMENT STATUS
========================================================= */

function updatePlacementStatusData(
    data
) {

    const statusData =
        data.placement_status ||
        data.placementStatus ||
        data.status_breakdown ||
        data.statusBreakdown;


    /*
        If backend directly provides
        placed/ongoing/unplaced fields.
    */

    if (!statusData) {

        const placed =
            getNumber(
                data,
                [
                    "placed_students"
                ]
            );


        const ongoing =
            getNumber(
                data,
                [
                    "ongoing_students",
                    "placement_ongoing"
                ]
            );


        const total =
            getNumber(
                data,
                [
                    "total_students"
                ]
            );


        const unplaced =
            Math.max(
                total -
                placed,
                0
            );


        const labels = [
            "Placed",
            "Placement Ongoing",
            "Yet to Place"
        ];


        const values = [
            placed,
            ongoing,
            unplaced
        ];


        initializePlacementStatusChart(
            labels,
            values
        );


        updatePlacementStatusLegend(
            labels,
            values
        );


        return;

    }


    const labels = [];

    const values = [];


    /*
        Array format
    */

    if (
        Array.isArray(statusData)
    ) {

        statusData.forEach(
            function (item) {

                const label =
                    item.status ||
                    item.label ||
                    item.name;


                if (!label) return;


                labels.push(
                    String(label)
                );


                values.push(
                    Number(
                        item.count ??
                        item.value ??
                        item.students ??
                        0
                    )
                );

            }
        );

    }


    /*
        Object format
    */

    else if (
        typeof statusData === "object"
    ) {

        Object.keys(statusData)
            .forEach(
                function (key) {

                    labels.push(
                        String(key)
                    );


                    values.push(
                        Number(
                            statusData[key] || 0
                        )
                    );

                }
            );

    }


    initializePlacementStatusChart(
        labels,
        values
    );


    updatePlacementStatusLegend(
        labels,
        values
    );

}


/* =========================================================
   STATUS CENTER
========================================================= */

function updatePlacementStatusCenter(
    total
) {

    const center =
        document.getElementById(
            "placementStatusCenter"
        );


    if (!center) return;


    center.innerHTML = `

        <strong>
            ${formatNumber(total)}
        </strong>

        <span>
            Students
        </span>

    `;

}


/* =========================================================
   STATUS LEGEND
========================================================= */

function updatePlacementStatusLegend(
    labels,
    values
) {

    const placedElement =
        document.getElementById(
            "placedCount"
        );


    const ongoingElement =
        document.getElementById(
            "ongoingCount"
        );


    const unplacedElement =
        document.getElementById(
            "unplacedCount"
        );


    /*
        Reset
    */

    if (placedElement) {
        placedElement.textContent = "0";
    }


    if (ongoingElement) {
        ongoingElement.textContent = "0";
    }


    if (unplacedElement) {
        unplacedElement.textContent = "0";
    }


    /*
        Match backend labels
    */

    labels.forEach(
        function (
            label,
            index
        ) {

            const normalized =
                String(label)
                    .toLowerCase()
                    .trim();


            const value =
                formatNumber(
                    values[index] || 0
                );


            /*
                IMPORTANT:
                Check ongoing FIRST because
                "Placement Ongoing" also contains
                the word "placed".
            */

            if (
                normalized.includes(
                    "ongoing"
                ) ||
                normalized.includes(
                    "process"
                )
            ) {

                if (ongoingElement) {

                    ongoingElement.textContent =
                        value;

                }

                return;

            }


            if (
                normalized.includes(
                    "placed"
                ) ||
                normalized === "selected"
            ) {

                if (placedElement) {

                    placedElement.textContent =
                        value;

                }

                return;

            }


            if (
                normalized.includes(
                    "yet"
                ) ||
                normalized.includes(
                    "unplaced"
                ) ||
                normalized.includes(
                    "not placed"
                )
            ) {

                if (unplacedElement) {

                    unplacedElement.textContent =
                        value;

                }

            }

        }
    );

}


/* =========================================================
   10. RECENT DRIVES
========================================================= */

function updateRecentDrives(data) {

    const drives =
        data.recent_drives ||
        data.recentDrives ||
        data.drives;


    const container =
        document.getElementById(
            "recentDrivesContainer"
        );


    if (!container) return;


    if (
        !Array.isArray(drives)
    ) {

        return;

    }


    container.innerHTML = "";


    if (
        drives.length === 0
    ) {

        container.innerHTML = `

            <div class="dashboard-empty-state">

                <i class="fa-solid fa-briefcase"></i>

                <span>
                    No recent placement drives
                </span>

            </div>

        `;

        return;

    }


    drives
        .slice(0, 5)
        .forEach(
            function (drive) {

                const item =
                    document.createElement(
                        "div"
                    );


                item.className =
                    "recent-drive-item";


                const company =
                    drive.company_name ||
                    drive.company ||
                    "Unknown Company";


                const role =
                    drive.job_role ||
                    drive.position ||
                    drive.role ||
                    drive.drive_name ||
                    "Placement Drive";


                const status =
                    drive.status ||
                    "Listed in Excel";
                const statusLower = String(status).toLowerCase();
                let statusCls = "status-held";
                if (statusLower.includes("pending") || statusLower.includes("listed")) {
                    statusCls = "status-pending";
                } else if (statusLower.includes("zero")) {
                    statusCls = "status-zero";
                } else if (statusLower.includes("postponed")) {
                    statusCls = "status-postponed";
                }

                let pkgText = "";
                if (drive.package_lpa !== null && drive.package_lpa !== undefined && drive.package_lpa !== "") {
                    const rawPkg = String(drive.package_lpa).trim();
                    pkgText = /^\d+(\.\d+)?$/.test(rawPkg) ? `${rawPkg} LPA` : rawPkg;
                }
                const meta = [drive.drive_date, pkgText]
                    .filter(Boolean)
                    .join(" · ");


                item.innerHTML = `

                    <div class="recent-drive-icon">

                        <i class="fa-solid fa-building"></i>

                    </div>


                    <div class="recent-drive-content">

                        <div class="recent-drive-company" title="${escapeHtml(company)}">
                            ${escapeHtml(company)}
                        </div>

                        <div class="recent-drive-role" title="${escapeHtml(role)}">
                            ${escapeHtml(role)}
                        </div>
                        ${meta ? `<div class="recent-drive-meta">${escapeHtml(meta)}</div>` : ""}

                    </div>


                    <span class="recent-drive-status ${statusCls}">
                        ${escapeHtml(status)}
                    </span>

                `;


                container.appendChild(
                    item
                );

            }
        );

}


/* =========================================================
   11. TOP COMPANIES
========================================================= */

function updateTopCompanies(data) {

    const companies =
        data.top_companies ||
        data.topCompanies ||
        data.companies;


    const container =
        document.getElementById(
            "topCompaniesContainer"
        );


    if (!container) return;


    if (
        !Array.isArray(companies)
    ) {

        return;

    }


    container.innerHTML = "";


    if (
        companies.length === 0
    ) {

        container.innerHTML = `

            <div class="dashboard-empty-state">

                <i class="fa-solid fa-building"></i>

                <span>
                    No company data available
                </span>

            </div>

        `;

        return;

    }


    companies
        .slice(0, 5)
        .forEach(
            function (
                company,
                index
            ) {

                const item =
                    document.createElement(
                        "div"
                    );


                item.className =
                    "top-company-item";


                const name =
                    company.company_name ||
                    company.name ||
                    "Company";


                const placed =
                    Number(
                        company.placed_students ??
                        company.placements ??
                        company.count ??
                        0
                    );


                item.innerHTML = `

                    <div class="company-rank rank-${index + 1}">
                        ${index + 1}
                    </div>


                    <div class="company-info">

                        <div class="company-name" title="${escapeHtml(name)}">
                            ${escapeHtml(name)}
                        </div>


                        <div class="company-placement-count">

                            ${formatNumber(placed)}
                            placed

                        </div>

                    </div>

                `;


                container.appendChild(
                    item
                );

            }
        );

}


/* =========================================================
   12. DASHBOARD ACTIONS
========================================================= */

function initializeDashboardActions() {

    const refreshButton =
        document.getElementById(
            "dashboardRefreshBtn"
        );


    if (refreshButton) {

        refreshButton.addEventListener(
            "click",
            function () {

                const filter =
                    document.getElementById(
                        "dashboardYearFilter"
                    );


                loadDashboardData(
                    filter
                        ? filter.value
                        : ""
                );

            }
        );

    }


    const quickLinks =
        document.querySelectorAll(
            ".dashboard-quick-link"
        );


    quickLinks.forEach(
        function (link) {

            link.addEventListener(
                "click",
                function () {

                    link.classList.add(
                        "clicked"
                    );

                }
            );

        }
    );

}


/* =========================================================
   13. THEME OBSERVER
========================================================= */

function initializeThemeObserver() {

    const observer =
        new MutationObserver(
            function (mutations) {

                mutations.forEach(
                    function (mutation) {

                        if (
                            mutation.attributeName ===
                            "class"
                        ) {

                            refreshChartsTheme();

                        }

                    }
                );

            }
        );


    observer.observe(
        document.documentElement,
        {
            attributes: true
        }
    );

}


/* =========================================================
   REFRESH CHART THEME
========================================================= */

function refreshChartsTheme() {

    const textColor =
        getChartTextColor();


    const gridColor =
        getChartGridColor();


    if (yearWiseChart) {

        if (
            yearWiseChart.options.scales.x &&
            yearWiseChart.options.scales.x.ticks
        ) {

            yearWiseChart.options
                .scales
                .x
                .ticks
                .color =
                    textColor;

        }


        if (
            yearWiseChart.options.scales.y &&
            yearWiseChart.options.scales.y.ticks
        ) {

            yearWiseChart.options
                .scales
                .y
                .ticks
                .color =
                    textColor;

        }


        if (
            yearWiseChart.options.scales.y &&
            yearWiseChart.options.scales.y.grid
        ) {

            yearWiseChart.options
                .scales
                .y
                .grid
                .color =
                    gridColor;

        }


        yearWiseChart.update(
            "none"
        );

    }


    if (placementStatusChart) {

        placementStatusChart.update(
            "none"
        );

    }

}


/* =========================================================
   CHART TEXT COLOR
========================================================= */

function getChartTextColor() {

    const isLight =
        document.documentElement
            .classList
            .contains(
                "light-mode"
            );


    return isLight
        ? "#6b7280"
        : "#9ca3af";

}


/* =========================================================
   CHART GRID COLOR
========================================================= */

function getChartGridColor() {

    const isLight =
        document.documentElement
            .classList
            .contains(
                "light-mode"
            );


    return isLight
        ? "rgba(107, 114, 128, 0.12)"
        : "rgba(156, 163, 175, 0.10)";

}


/* =========================================================
   DASHBOARD ERROR
========================================================= */

function showDashboardError(
    show = true
) {

    const error =
        document.getElementById(
            "dashboardError"
        );


    if (!error) return;


    error.style.display =
        show
            ? "flex"
            : "none";

}


/* =========================================================
   HTML ESCAPE
========================================================= */

function escapeHtml(
    value
) {

    if (
        value === null ||
        value === undefined
    ) {

        return "";

    }


    return String(value)
        .replace(
            /&/g,
            "&amp;"
        )
        .replace(
            /</g,
            "&lt;"
        )
        .replace(
            />/g,
            "&gt;"
        )
        .replace(
            /"/g,
            "&quot;"
        )
        .replace(
            /'/g,
            "&#039;"
        );

}


/* =========================================================
   WINDOW RESIZE
========================================================= */

window.addEventListener(
    "resize",
    function () {

        if (yearWiseChart) {

            yearWiseChart.resize();

        }


        if (placementStatusChart) {

            placementStatusChart.resize();

        }

    }
);