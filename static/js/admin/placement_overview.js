/* =========================================================
   CAMPUS ADMIN PORTAL
   PLACEMENT OVERVIEW
   FULL DATABASE CONNECTED JS
========================================================= */

"use strict";


/* =========================================================
   GLOBAL STATE
========================================================= */

let placementDrives = [];

let filteredDrives = [];

let currentPage = 1;

const rowsPerPage = 8;

let placementTrendChart = null;

let branchPlacementChart = null;

let currentDriveDetails = null;


/* =========================================================
   DOM READY
========================================================= */

document.addEventListener(
    "DOMContentLoaded",
    () => {

        initializePlacementOverview();

    }
);


/* =========================================================
   INITIALIZE
========================================================= */

function initializePlacementOverview() {

    initializeDate();

    initializeFilters();

    initializeSearch();

    initializeButtons();

    initializeModal();

    initializeThemeObserver();

    loadPlacementOverview();

}


/* =========================================================
   DATE
========================================================= */

function initializeDate() {

    const element =
        document.getElementById(
            "overviewDate"
        );


    if (!element) return;


    element.textContent =
        new Date().toLocaleDateString(
            "en-IN",
            {
                weekday: "short",
                day: "2-digit",
                month: "short",
                year: "numeric"
            }
        );

}


/* =========================================================
   LOAD PLACEMENT OVERVIEW
========================================================= */

async function loadPlacementOverview() {

    try {

        setLoading(true);


        const params =
            buildFilterParams();


        const query =
            params.toString();


        const url =
            "/api/admin/placement-overview" +
            (
                query
                    ? "?" + query
                    : ""
            );


        const response =
            await fetch(
                url,
                {
                    method: "GET",

                    headers: {
                        "Accept":
                            "application/json"
                    },

                    credentials:
                        "same-origin"
                }
            );


        if (!response.ok) {

            throw new Error(
                `HTTP ${response.status}`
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
                "Unable to load placement overview."
            );

        }


        const data =
            result.data || {};


        updateStats(data);

        populateFilterOptions(data);

        loadDrives(data);

        loadTrendData(data);

        loadBranchData(data);


    } catch (error) {

        console.error(
            "PLACEMENT OVERVIEW ERROR:",
            error
        );


        showPageError(
            error.message
        );


        updateStats({});

        placementDrives = [];

        filteredDrives = [];

        renderDriveTable();

        renderTrendChart(
            [],
            []
        );

        renderBranchChart(
            [],
            []
        );


    } finally {

        setLoading(false);

    }

}


/* =========================================================
   BUILD FILTER PARAMS
========================================================= */

function buildFilterParams() {

    const params =
        new URLSearchParams();


    const year =
        getValue(
            "academicYearFilter"
        );


    const branchId =
        getValue(
            "branchFilter"
        );


    const companyId =
        getValue(
            "companyFilter"
        );


    const status =
        getValue(
            "driveStatusFilter"
        );


    const search =
        getValue(
            "driveSearch"
        ).trim();


    if (year) {

        params.set(
            "year",
            year
        );

    }


    if (branchId) {

        params.set(
            "branch_id",
            branchId
        );

    }


    if (companyId) {

        params.set(
            "company_id",
            companyId
        );

    }


    if (status) {

        /*
         * Backend expects actual DB drive_status.
         */

        params.set(
            "status",
            getBackendDriveStatus(
                status
            )
        );

    }


    if (search) {

        params.set(
            "search",
            search
        );

    }


    return params;

}


/* =========================================================
   STATS
========================================================= */

function updateStats(data) {

    const totalDrives =
        toNumber(
            data.total_drives
        );


    const totalCompanies =
        toNumber(
            data.total_companies ??
            data.participating_companies
        );


    const placedStudents =
        toNumber(
            data.placed_students
        );


    const totalStudents =
        toNumber(
            data.total_students
        );


    let placementPercentage =
        toNumber(
            data.placement_percentage
        );


    /*
     * If backend doesn't provide percentage,
     * calculate it safely.
     */

    if (
        !data.placement_percentage &&
        totalStudents > 0
    ) {

        placementPercentage =
            (
                placedStudents /
                totalStudents
            ) * 100;

    }


    setText(
        "totalPlacementDrives",
        formatNumber(
            totalDrives
        )
    );


    setText(
        "participatingCompanies",
        formatNumber(
            totalCompanies
        )
    );


    setText(
        "overviewStudentsPlaced",
        formatNumber(
            placedStudents
        )
    );


    setText(
        "overviewPlacementPercentage",
        placementPercentage.toFixed(1) +
        "%"
    );


    setText(
        "driveGrowth",
        "Current"
    );


    setText(
        "companyGrowth",
        "Current"
    );


    setText(
        "placementGrowth",
        "Current"
    );


    setText(
        "percentageGrowth",
        "Current"
    );

}


/* =========================================================
   FILTER OPTIONS
========================================================= */

function populateFilterOptions(data) {

    const filters =
        data.filters || {};


    populateYearFilter(
        filters.sessions || []
    );


    populateCompanyFilter(
        filters.companies || []
    );


    populateBranchFilter(
        filters.branches || []
    );

}


/* =========================================================
   YEAR FILTER
========================================================= */

function populateYearFilter(
    sessions
) {

    const filter =
        document.getElementById(
            "academicYearFilter"
        );


    if (!filter) return;


    const selected =
        filter.value;


    filter.innerHTML = `

        <option value="">
            All Years
        </option>

    `;


    if (
        !Array.isArray(sessions)
    ) {

        return;

    }


    sessions.forEach(
        session => {

            if (
                !session.session_name
            ) {

                return;

            }


            const option =
                document.createElement(
                    "option"
                );


            option.value =
                session.session_name;


            option.textContent =
                session.session_name;


            filter.appendChild(
                option
            );

        }
    );


    if (
        selected &&
        [...filter.options]
            .some(
                option =>
                    option.value ===
                    selected
            )
    ) {

        filter.value =
            selected;

    }

}


/* =========================================================
   COMPANY FILTER
========================================================= */

function populateCompanyFilter(
    companies
) {

    const filter =
        document.getElementById(
            "companyFilter"
        );


    if (!filter) return;


    const selected =
        filter.value;


    filter.innerHTML = `

        <option value="">
            All Companies
        </option>

    `;


    if (
        !Array.isArray(companies)
    ) {

        return;

    }


    companies.forEach(
        company => {

            if (
                !company.company_id
            ) {

                return;

            }


            const option =
                document.createElement(
                    "option"
                );


            option.value =
                company.company_id;


            option.textContent =
                company.company_name ||
                "Unnamed Company";


            filter.appendChild(
                option
            );

        }
    );


    if (
        selected &&
        [...filter.options]
            .some(
                option =>
                    option.value ===
                    selected
            )
    ) {

        filter.value =
            selected;

    }

}


/* =========================================================
   BRANCH FILTER
========================================================= */

function populateBranchFilter(
    branches
) {

    const filter =
        document.getElementById(
            "branchFilter"
        );


    if (!filter) return;


    const selected =
        filter.value;


    filter.innerHTML = `

        <option value="">
            All Branches
        </option>

    `;


    if (
        !Array.isArray(branches)
    ) {

        return;

    }


    branches.forEach(
        branch => {

            if (
                !branch.branch_id
            ) {

                return;

            }


            const option =
                document.createElement(
                    "option"
                );


            option.value =
                branch.branch_id;


            option.textContent =
                (
                    branch.branch_code
                        ? branch.branch_code +
                          " - "
                        : ""
                ) +
                (
                    branch.branch_name ||
                    "Unnamed Branch"
                );


            filter.appendChild(
                option
            );

        }
    );


    if (
        selected &&
        [...filter.options]
            .some(
                option =>
                    option.value ===
                    selected
            )
    ) {

        filter.value =
            selected;

    }

}


/* =========================================================
   LOAD DRIVES
========================================================= */

function loadDrives(data) {

    const drives =
        data.drives ||
        data.recent_drives ||
        [];


    placementDrives =
        Array.isArray(drives)
            ? drives.map(
                normalizeDrive
            )
            : [];


    filteredDrives =
        [...placementDrives];


    currentPage = 1;


    renderDriveTable();

}


/* =========================================================
   NORMALIZE DRIVE
========================================================= */

function normalizeDrive(
    drive,
    index
) {

    return {

        id:
            drive.drive_id ||
            drive.id ||
            index + 1,

        companyId:
            drive.company_id ||
            null,

        company:
            drive.company_name ||
            drive.company ||
            "Unknown Company",

        companyCode:
            drive.company_code ||
            "",

        role:
            drive.job_role ||
            drive.position ||
            drive.role ||
            drive.drive_name ||
            "Placement Drive",

        driveName:
            drive.drive_name ||
            "",

        branches:
            drive.eligible_branches ||
            drive.branches ||
            "All Eligible Branches",

        batches:
            drive.eligible_batches ||
            "All Batches",

        date:
            drive.drive_date ||
            drive.date ||
            null,

        deadline:
            drive.application_deadline ||
            null,

        registered:
            toNumber(
                drive.students_registered ??
                drive.registered_students ??
                drive.registered
            ),

        placed:
            toNumber(
                drive.placed_students ??
                drive.placed
            ),

        packageLpa:
            drive.package_lpa ??
            null,

        location:
            drive.work_location ||
            "",

        status:
            normalizeStatus(
                drive.drive_status ||
                drive.status
            )

    };

}


/* =========================================================
   RENDER DRIVE TABLE
========================================================= */

function renderDriveTable() {

    const tbody =
        document.getElementById(
            "placementDrivesTableBody"
        );


    const empty =
        document.getElementById(
            "drivesEmptyState"
        );


    if (!tbody) return;


    tbody.innerHTML = "";


    if (
        !filteredDrives.length
    ) {

        if (empty) {

            empty.style.display =
                "block";

        }


        updateResultCount(0);

        renderPagination();

        return;

    }


    if (empty) {

        empty.style.display =
            "none";

    }


    const start =
        (
            currentPage -
            1
        ) *
        rowsPerPage;


    const end =
        start +
        rowsPerPage;


    const pageData =
        filteredDrives.slice(
            start,
            end
        );


    pageData.forEach(
        (
            drive,
            index
        ) => {

            const row =
                document.createElement(
                    "tr"
                );


            row.innerHTML = `

                <td>
                    ${start + index + 1}
                </td>


                <td>

                    <div class="company-cell">

                        <span class="company-logo">

                            <i class="fa-solid fa-building"></i>

                        </span>

                        <span>

                            ${escapeHtml(
                                drive.company
                            )}

                        </span>

                    </div>

                </td>


                <td>

                    <span class="job-role">

                        ${escapeHtml(
                            drive.role
                        )}

                    </span>

                </td>


                <td>

                    <span class="branch-text">

                        ${escapeHtml(
                            drive.branches
                        )}

                    </span>

                </td>


                <td>

                    ${formatDate(
                        drive.date
                    )}

                </td>


                <td>

                    <strong>

                        ${formatNumber(
                            drive.registered
                        )}

                    </strong>

                </td>


                <td>

                    <span
                        class="
                            drive-status
                            ${getStatusClass(
                                drive.status
                            )}
                        "
                    >

                        ${escapeHtml(
                            formatDisplayStatus(
                                drive.status
                            )
                        )}

                    </span>

                </td>


                <td>

                    <button
                        type="button"
                        class="view-drive-btn"
                        data-drive-id="${escapeHtml(
                            drive.id
                        )}"
                    >

                        <i
                            class="fa-regular fa-eye"
                        ></i>

                        View

                    </button>

                </td>

            `;


            tbody.appendChild(
                row
            );

        }
    );


    tbody
        .querySelectorAll(
            ".view-drive-btn"
        )
        .forEach(
            button => {

                button.addEventListener(
                    "click",
                    () => {

                        openDriveDetail(
                            button.dataset.driveId
                        );

                    }
                );

            }
        );


    updateResultCount(
        filteredDrives.length
    );


    renderPagination();

}


/* =========================================================
   SEARCH
========================================================= */

function initializeSearch() {

    const search =
        document.getElementById(
            "driveSearch"
        );


    if (!search) return;


    let timer = null;


    search.addEventListener(
        "input",
        () => {

            clearTimeout(
                timer
            );


            timer =
                setTimeout(
                    () => {

                        applyLocalFilters();

                    },
                    250
                );

        }
    );

}


/* =========================================================
   FILTERS
========================================================= */

function initializeFilters() {

    const apply =
        document.getElementById(
            "applyFiltersBtn"
        );


    const clear =
        document.getElementById(
            "clearFiltersBtn"
        );


    if (apply) {

        apply.addEventListener(
            "click",
            () => {

                /*
                 * Filters are sent to backend,
                 * so actual DB filtering happens.
                 */

                currentPage = 1;

                loadPlacementOverview();

            }
        );

    }


    if (clear) {

        clear.addEventListener(
            "click",
            clearDriveFilters
        );

    }

}


/* =========================================================
   LOCAL SEARCH
========================================================= */

function applyLocalFilters() {

    const search =
        getValue(
            "driveSearch"
        )
        .trim()
        .toLowerCase();


    if (!search) {

        filteredDrives =
            [...placementDrives];

    } else {

        filteredDrives =
            placementDrives.filter(
                drive => {

                    return (

                        String(
                            drive.company
                        )
                        .toLowerCase()
                        .includes(
                            search
                        )

                        ||

                        String(
                            drive.role
                        )
                        .toLowerCase()
                        .includes(
                            search
                        )

                        ||

                        String(
                            drive.driveName
                        )
                        .toLowerCase()
                        .includes(
                            search
                        )

                        ||

                        String(
                            drive.branches
                        )
                        .toLowerCase()
                        .includes(
                            search
                        )

                    );

                }
            );

    }


    currentPage = 1;


    renderDriveTable();

}


/* =========================================================
   CLEAR FILTERS
========================================================= */

function clearDriveFilters() {

    setValue(
        "academicYearFilter",
        ""
    );


    setValue(
        "branchFilter",
        ""
    );


    setValue(
        "companyFilter",
        ""
    );


    setValue(
        "driveStatusFilter",
        ""
    );


    setValue(
        "driveSearch",
        ""
    );


    currentPage = 1;


    loadPlacementOverview();

}


/* =========================================================
   PAGINATION
========================================================= */

function renderPagination() {

    const container =
        document.getElementById(
            "drivePagination"
        );


    if (!container) return;


    container.innerHTML = "";


    const totalPages =
        Math.ceil(
            filteredDrives.length /
            rowsPerPage
        );


    if (
        totalPages <= 1
    ) {

        return;

    }


    /*
     * Previous
     */

    const previous =
        document.createElement(
            "button"
        );


    previous.type =
        "button";


    previous.className =
        "pagination-button";


    previous.innerHTML =
        '<i class="fa-solid fa-chevron-left"></i>';


    previous.disabled =
        currentPage === 1;


    previous.addEventListener(
        "click",
        () => {

            if (
                currentPage > 1
            ) {

                currentPage--;

                renderDriveTable();

            }

        }
    );


    container.appendChild(
        previous
    );


    /*
     * Pages
     */

    for (
        let page = 1;
        page <= totalPages;
        page++
    ) {

        const button =
            document.createElement(
                "button"
            );


        button.type =
            "button";


        button.className =
            "pagination-button" +
            (
                page === currentPage
                    ? " active"
                    : ""
            );


        button.textContent =
            page;


        button.addEventListener(
            "click",
            () => {

                currentPage =
                    page;

                renderDriveTable();

            }
        );


        container.appendChild(
            button
        );

    }


    /*
     * Next
     */

    const next =
        document.createElement(
            "button"
        );


    next.type =
        "button";


    next.className =
        "pagination-button";


    next.innerHTML =
        '<i class="fa-solid fa-chevron-right"></i>';


    next.disabled =
        currentPage ===
        totalPages;


    next.addEventListener(
        "click",
        () => {

            if (
                currentPage <
                totalPages
            ) {

                currentPage++;

                renderDriveTable();

            }

        }
    );


    container.appendChild(
        next
    );

}


/* =========================================================
   TREND DATA
========================================================= */

function loadTrendData(
    data
) {

    const yearData =
        data.year_wise ||
        data.yearWise ||
        data.yearly_placements ||
        [];


    const labels = [];

    const values = [];


    if (
        Array.isArray(yearData)
    ) {

        yearData.forEach(
            item => {

                const year =
                    item.placement_year ??
                    item.year;


                const count =
                    item.placed_students ??
                    item.placed ??
                    item.count ??
                    0;


                if (
                    year === null ||
                    year === undefined
                ) {

                    return;

                }


                labels.push(
                    String(year)
                );


                values.push(
                    toNumber(count)
                );

            }
        );

    }


    renderTrendChart(
        labels,
        values
    );

}


/* =========================================================
   TREND CHART
========================================================= */

function renderTrendChart(
    labels,
    values
) {

    const canvas =
        document.getElementById(
            "placementTrendChart"
        );


    const empty =
        document.getElementById(
            "trendChartEmpty"
        );


    if (!canvas) return;


    if (
        !labels.length
    ) {

        destroyTrendChart();


        if (empty) {

            empty.style.display =
                "flex";

        }


        return;

    }


    if (empty) {

        empty.style.display =
            "none";

    }


    if (
        typeof Chart ===
        "undefined"
    ) {

        console.warn(
            "Chart.js is not loaded."
        );

        return;

    }


    const ctx =
        canvas.getContext(
            "2d"
        );


    destroyTrendChart();


    placementTrendChart =
        new Chart(
            ctx,
            {

                type: "bar",

                data: {

                    labels: labels,

                    datasets: [

                        {

                            label:
                                "Students Placed",

                            data: values,

                            borderWidth: 0,

                            borderRadius: 5,

                            maxBarThickness: 45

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

                        }

                    },


                    scales: {

                        x: {

                            grid: {

                                display: false

                            },

                            ticks: {

                                color:
                                    getChartTextColor(),

                                font: {

                                    size: 10

                                }

                            }

                        },


                        y: {

                            beginAtZero: true,

                            ticks: {

                                precision: 0,

                                color:
                                    getChartTextColor(),

                                font: {

                                    size: 10

                                }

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
   BRANCH DATA
========================================================= */

function loadBranchData(
    data
) {

    const branchData =
        data.branch_wise ||
        data.branchWise ||
        data.branch_placements ||
        [];


    const labels = [];

    const values = [];


    if (
        Array.isArray(branchData)
    ) {

        branchData.forEach(
            item => {

                const name =
                    item.branch_name ||
                    item.name ||
                    item.branch;


                if (!name) return;


                labels.push(
                    String(name)
                );


                values.push(
                    toNumber(
                        item.placed_students ??
                        item.placed ??
                        item.count
                    )
                );

            }
        );

    }


    renderBranchChart(
        labels,
        values
    );

}


/* =========================================================
   BRANCH CHART
========================================================= */

function renderBranchChart(
    labels,
    values
) {

    const canvas =
        document.getElementById(
            "branchPlacementChart"
        );


    const center =
        document.getElementById(
            "branchChartCenter"
        );


    const legend =
        document.getElementById(
            "branchPlacementLegend"
        );


    if (!canvas) return;


    const total =
        values.reduce(
            (
                sum,
                value
            ) =>
                sum +
                toNumber(value),
            0
        );


    if (center) {

        center.innerHTML = `

            <strong>
                ${formatNumber(total)}
            </strong>

            <span>
                Placed
            </span>

        `;

    }


    if (
        !labels.length ||
        total === 0
    ) {

        destroyBranchChart();


        if (legend) {

            legend.innerHTML = `

                <div class="chart-empty-small">

                    No branch data available.

                </div>

            `;

        }


        return;

    }


    if (
        typeof Chart ===
        "undefined"
    ) {

        return;

    }


    const ctx =
        canvas.getContext(
            "2d"
        );


    destroyBranchChart();


    branchPlacementChart =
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

                        }

                    }

                }

            }
        );


    if (legend) {

        legend.innerHTML = "";


        labels.forEach(
            (
                label,
                index
            ) => {

                const item =
                    document.createElement(
                        "div"
                    );


                item.className =
                    "branch-legend-item";


                const value =
                    toNumber(
                        values[index]
                    );


                const percentage =
                    total > 0
                        ? (
                            value /
                            total
                        ) *
                        100
                        : 0;


                item.innerHTML = `

                    <span
                        class="branch-legend-dot"
                    ></span>

                    <span
                        class="branch-legend-name"
                    >

                        ${escapeHtml(
                            label
                        )}

                    </span>

                    <span
                        class="branch-legend-value"
                    >

                        ${percentage.toFixed(
                            1
                        )}%

                    </span>

                `;


                legend.appendChild(
                    item
                );

            }
        );

    }

}


/* =========================================================
   OPEN DRIVE DETAIL
========================================================= */

async function openDriveDetail(
    driveId
) {

    const modal =
        document.getElementById(
            "driveDetailModal"
        );


    if (!modal) return;


    try {

        openModal(
            modal
        );


        renderDriveDetailLoading();


        const response =
            await fetch(
                "/api/admin/placement-drives/" +
                encodeURIComponent(
                    driveId
                ) +
                "/details",
                {
                    method: "GET",

                    headers: {
                        "Accept":
                            "application/json"
                    },

                    credentials:
                        "same-origin"
                }
            );


        const result =
            await response.json();


        if (
            !response.ok ||
            !result.success
        ) {

            throw new Error(
                result?.message ||
                "Unable to load drive details."
            );

        }


        const data =
            result.data || {};


        currentDriveDetails =
            data;


        const drive =
            data.drive || {};


        setText(
            "modalCompanyName",
            drive.company_name ||
            "Company"
        );


        setText(
            "modalJobRole",
            drive.job_role ||
            drive.drive_name ||
            "Placement Drive"
        );


        setText(
            "modalDriveDate",
            formatDate(
                drive.drive_date
            )
        );


        setText(
            "modalRegisteredStudents",
            formatNumber(
                data.summary?.registered ||
                0
            )
        );


        setText(
            "modalPlacedStudents",
            formatNumber(
                data.summary?.selected ||
                0
            )
        );


        setText(
            "modalDriveStatus",
            formatDisplayStatus(
                drive.drive_status
            )
        );


        renderActualRounds(
            data.rounds || []
        );


        renderActualStudents(
            data.students || []
        );


    } catch (error) {

        console.error(
            "DRIVE DETAIL ERROR:",
            error
        );


        renderDriveDetailError(
            error.message
        );

    }

}


/* =========================================================
   DRIVE DETAIL LOADING
========================================================= */

function renderDriveDetailLoading() {

    setText(
        "modalCompanyName",
        "Loading..."
    );


    setText(
        "modalJobRole",
        "Please wait"
    );


    setText(
        "modalDriveDate",
        "—"
    );


    setText(
        "modalRegisteredStudents",
        "—"
    );


    setText(
        "modalPlacedStudents",
        "—"
    );


    setText(
        "modalDriveStatus",
        "Loading"
    );


    const rounds =
        document.getElementById(
            "roundSummaryGrid"
        );


    if (rounds) {

        rounds.innerHTML = `

            <div class="round-empty">

                <i
                    class="
                        fa-solid
                        fa-spinner
                        fa-spin
                    "
                ></i>

                <span>
                    Loading recruitment rounds...
                </span>

            </div>

        `;

    }


    const students =
        document.getElementById(
            "roundStudentTableBody"
        );


    if (students) {

        students.innerHTML = `

            <tr>

                <td
                    colspan="6"
                    class="table-loading"
                >

                    <i
                        class="
                            fa-solid
                            fa-spinner
                            fa-spin
                        "
                    ></i>

                    Loading student round data...

                </td>

            </tr>

        `;

    }

}


/* =========================================================
   ROUND DATA
========================================================= */

function renderActualRounds(
    rounds
) {

    const container =
        document.getElementById(
            "roundSummaryGrid"
        );


    if (!container) return;


    container.innerHTML = "";


    if (
        !Array.isArray(rounds) ||
        !rounds.length
    ) {

        renderRoundPlaceholder();

        return;

    }


    rounds.forEach(
        round => {

            const card =
                document.createElement(
                    "div"
                );


            card.className =
                "round-summary-card";


            card.innerHTML = `

                <div class="round-number">

                    ROUND
                    ${escapeHtml(
                        round.round_number
                    )}

                </div>


                <div class="round-name">

                    ${escapeHtml(
                        round.round_name ||
                        "Recruitment Round"
                    )}

                </div>


                <div class="round-count">

                    Passed:

                    <strong>
                        ${formatNumber(
                            round.passed_count
                        )}
                    </strong>

                </div>


                <div class="round-count">

                    Failed:

                    <strong>
                        ${formatNumber(
                            round.failed_count
                        )}
                    </strong>

                </div>


                <div class="round-count">

                    Absent:

                    <strong>
                        ${formatNumber(
                            round.absent_count
                        )}
                    </strong>

                </div>


                ${
                    toNumber(
                        round.on_hold_count
                    ) > 0
                        ? `

                            <div class="round-count">

                                On Hold:

                                <strong>
                                    ${formatNumber(
                                        round.on_hold_count
                                    )}
                                </strong>

                            </div>

                          `
                        : ""
                }

            `;


            container.appendChild(
                card
            );

        }
    );

}


/* =========================================================
   ROUND PLACEHOLDER
========================================================= */

function renderRoundPlaceholder() {

    const container =
        document.getElementById(
            "roundSummaryGrid"
        );


    if (!container) return;


    container.innerHTML = `

        <div class="round-empty">

            <i
                class="
                    fa-solid
                    fa-layer-group
                "
            ></i>

            <span>

                No recruitment rounds have been
                configured for this drive.

            </span>

        </div>

    `;

}


/* =========================================================
   STUDENT ROUND DATA
========================================================= */

function renderActualStudents(
    students
) {

    const tbody =
        document.getElementById(
            "roundStudentTableBody"
        );


    if (!tbody) return;


    tbody.innerHTML = "";


    if (
        !Array.isArray(students) ||
        !students.length
    ) {

        tbody.innerHTML = `

            <tr>

                <td
                    colspan="6"
                    class="table-loading"
                >

                    No students have applied
                    to this placement drive.

                </td>

            </tr>

        `;

        return;

    }


    students.forEach(
        student => {

            const row =
                document.createElement(
                    "tr"
                );


            const currentRound =
                student.current_round;


            const exitRound =
                student.exit_round;


            let status =
                student.final_status ||
                student.application_status ||
                "APPLIED";


            /*
             * If student was eliminated,
             * show actual elimination result.
             */

            if (exitRound) {

                status =
                    student.exit_status ||
                    "FAILED";

            }


            const currentRoundText =
                currentRound
                    ? (
                        "Round " +
                        (
                            currentRound.round_number ??
                            ""
                        ) +
                        " — " +
                        (
                            currentRound.round_name ||
                            ""
                        )
                    )
                    : "—";


            const exitRoundText =
                exitRound
                    ? (
                        "Round " +
                        (
                            exitRound.round_number ??
                            ""
                        ) +
                        " — " +
                        (
                            exitRound.round_name ||
                            ""
                        )
                    )
                    : "—";


            row.innerHTML = `

                <td>

                    <div
                        class="student-name-cell"
                    >

                        ${escapeHtml(
                            student.student_name ||
                            "Unknown Student"
                        )}

                    </div>

                </td>


                <td>

                    ${escapeHtml(
                        student.registration_no ||
                        "—"
                    )}

                </td>


                <td>

                    ${escapeHtml(
                        currentRoundText
                    )}

                </td>


                <td>

                    <span
                        class="
                            round-result
                            ${getResultClass(
                                status
                            )}
                        "
                    >

                        ${escapeHtml(
                            formatResultStatus(
                                status
                            )
                        )}

                    </span>

                </td>


                <td>

                    ${
                        exitRound
                            ? `
                                <span
                                    class="exit-round-text"
                                >

                                    ${escapeHtml(
                                        exitRoundText
                                    )}

                                </span>
                              `
                            : "—"
                    }

                </td>


                <td>

                    <button
                        type="button"
                        class="
                            view-drive-btn
                            student-timeline-btn
                        "
                    >

                        <i
                            class="
                                fa-regular
                                fa-eye
                            "
                        ></i>

                        Timeline

                    </button>

                </td>

            `;


            tbody.appendChild(
                row
            );


            const timelineButton =
                row.querySelector(
                    ".student-timeline-btn"
                );


            if (timelineButton) {

                timelineButton.addEventListener(
                    "click",
                    () => {

                        openStudentTimeline(
                            student
                        );

                    }
                );

            }

        }
    );

}


/* =========================================================
   STUDENT ROUND ERROR
========================================================= */

function renderStudentRoundError(
    message
) {

    const tbody =
        document.getElementById(
            "roundStudentTableBody"
        );


    if (!tbody) return;


    tbody.innerHTML = `

        <tr>

            <td
                colspan="6"
                class="table-loading"
            >

                ${escapeHtml(
                    message ||
                    "Unable to load student round data."
                )}

            </td>

        </tr>

    `;

}


/* =========================================================
   DRIVE DETAIL ERROR
========================================================= */

function renderDriveDetailError(
    message
) {

    setText(
        "modalCompanyName",
        "Unable to load"
    );


    setText(
        "modalJobRole",
        message ||
        "Drive details unavailable"
    );


    setText(
        "modalDriveDate",
        "—"
    );


    setText(
        "modalRegisteredStudents",
        "—"
    );


    setText(
        "modalPlacedStudents",
        "—"
    );


    setText(
        "modalDriveStatus",
        "Error"
    );


    renderStudentRoundError(
        message
    );


    const rounds =
        document.getElementById(
            "roundSummaryGrid"
        );


    if (rounds) {

        rounds.innerHTML = `

            <div class="round-empty">

                <i
                    class="
                        fa-solid
                        fa-triangle-exclamation
                    "
                ></i>

                <span>

                    ${escapeHtml(
                        message ||
                        "Unable to load round data."
                    )}

                </span>

            </div>

        `;

    }

}


/* =========================================================
   STUDENT TIMELINE
========================================================= */

function openStudentTimeline(
    student
) {

    const modal =
        document.getElementById(
            "studentTimelineModal"
        );


    if (!modal) return;


    setText(
        "timelineStudentName",
        student.student_name ||
        "Student"
    );


    const branch =
        student.branch_name ||
        "Branch not available";


    const registration =
        student.registration_no ||
        "Registration unavailable";


    setText(
        "timelineStudentInfo",

        registration +
        " • " +
        branch
    );


    renderStudentTimeline(
        student
    );


    openModal(
        modal
    );

}


/* =========================================================
   STUDENT TIMELINE
========================================================= */

function renderStudentTimeline(
    student
) {

    const timeline =
        document.getElementById(
            "recruitmentTimeline"
        );


    if (!timeline) return;


    timeline.innerHTML = "";


    const rounds =
        Array.isArray(
            student.rounds
        )
            ? [...student.rounds]
            : [];


    rounds.sort(
        (
            a,
            b
        ) =>
            toNumber(
                a.round_number
            ) -
            toNumber(
                b.round_number
            )
    );


    /*
     * Application event
     */

    appendTimelineItem(
        timeline,
        {
            icon:
                "fa-paper-plane",

            title:
                "Application Submitted",

            description:
                "Student applied for this placement drive.",

            status:
                student.application_status ||
                "APPLIED",

            type:
                "application"
        }
    );


    /*
     * Recruitment rounds
     */

    rounds.forEach(
        round => {

            const result =
                round.result_status ||
                "PENDING";


            let description =
                "";


            if (
                round.rejection_reason
            ) {

                description =
                    "Reason: " +
                    round.rejection_reason;

            } else if (
                round.remarks
            ) {

                description =
                    round.remarks;

            } else {

                description =
                    getRoundDescription(
                        result
                    );

            }


            appendTimelineItem(
                timeline,
                {

                    icon:
                        getTimelineIcon(
                            result
                        ),

                    title:
                        "Round " +
                        (
                            round.round_number ??
                            ""
                        ) +
                        " — " +
                        (
                            round.round_name ||
                            "Recruitment Round"
                        ),

                    description:
                        description,

                    status:
                        result,

                    type:
                        getTimelineType(
                            result
                        ),

                    date:
                        round.result_date

                }
            );

        }
    );


    /*
     * Final result
     */

    if (
        student.final_status
    ) {

        appendTimelineItem(
            timeline,
            {

                icon:
                    student.final_status ===
                    "SELECTED"
                        ? "fa-trophy"
                        : "fa-flag-checkered",

                title:
                    "Final Status",

                description:
                    student.final_status ===
                    "SELECTED"
                        ? "Student was selected."
                        : "Recruitment process completed.",

                status:
                    student.final_status,

                type:
                    student.final_status ===
                    "SELECTED"
                        ? "success"
                        : "neutral"

            }
        );

    }


    if (
        !rounds.length &&
        !student.final_status
    ) {

        timeline.innerHTML = `

            <div class="timeline-empty">

                <i
                    class="
                        fa-solid
                        fa-route
                    "
                ></i>

                <span>

                    No recruitment round results
                    have been recorded yet.

                </span>

            </div>

        `;

    }

}


/* =========================================================
   TIMELINE ITEM
========================================================= */

function appendTimelineItem(
    container,
    item
) {

    const element =
        document.createElement(
            "div"
        );


    element.className =
        "timeline-item";


    element.innerHTML = `

        <div class="timeline-dot">

            <i
                class="
                    fa-solid
                    ${escapeHtml(
                        item.icon ||
                        "fa-circle"
                    )}
                "
            ></i>

        </div>


        <div class="timeline-content">

            <strong>

                ${escapeHtml(
                    item.title
                )}

            </strong>


            <span>

                ${escapeHtml(
                    item.description ||
                    ""
                )}

            </span>


            ${
                item.date
                    ? `

                        <span>

                            ${formatDate(
                                item.date
                            )}

                        </span>

                      `
                    : ""
            }


            <div class="timeline-status">

                <span
                    class="
                        round-result
                        ${getResultClass(
                            item.status
                        )}
                    "
                >

                    ${escapeHtml(
                        formatResultStatus(
                            item.status
                        )
                    )}

                </span>

            </div>

        </div>

    `;


    container.appendChild(
        element
    );

}


/* =========================================================
   ROUND DESCRIPTION
========================================================= */

function getRoundDescription(
    status
) {

    switch (
        String(status)
            .toUpperCase()
    ) {

        case "PASSED":

            return "Student cleared this round.";

        case "FAILED":

            return "Student was eliminated in this round.";

        case "ABSENT":

            return "Student did not attend this round.";

        case "DISQUALIFIED":

            return "Student was disqualified in this round.";

        case "ON_HOLD":

            return "Student is currently on hold.";

        case "SCHEDULED":

            return "Round is scheduled.";

        case "PENDING":

            return "Result is pending.";

        default:

            return "Round result recorded.";

    }

}


/* =========================================================
   TIMELINE ICON
========================================================= */

function getTimelineIcon(
    status
) {

    switch (
        String(status)
            .toUpperCase()
    ) {

        case "PASSED":
            return "fa-check";

        case "FAILED":
            return "fa-xmark";

        case "ABSENT":
            return "fa-user-xmark";

        case "DISQUALIFIED":
            return "fa-ban";

        case "ON_HOLD":
            return "fa-pause";

        case "SCHEDULED":
            return "fa-calendar";

        default:
            return "fa-clock";

    }

}


/* =========================================================
   TIMELINE TYPE
========================================================= */

function getTimelineType(
    status
) {

    switch (
        String(status)
            .toUpperCase()
    ) {

        case "PASSED":
            return "success";

        case "FAILED":
        case "DISQUALIFIED":
        case "ABSENT":
            return "error";

        case "ON_HOLD":
        case "PENDING":
        case "SCHEDULED":
            return "pending";

        default:
            return "neutral";

    }

}


/* =========================================================
   MODALS
========================================================= */

function initializeModal() {

    const driveModal =
        document.getElementById(
            "driveDetailModal"
        );


    const timelineModal =
        document.getElementById(
            "studentTimelineModal"
        );


    const closeDrive =
        document.getElementById(
            "closeDriveModal"
        );


    const closeTimeline =
        document.getElementById(
            "closeTimelineModal"
        );


    if (closeDrive) {

        closeDrive.addEventListener(
            "click",
            () => {

                closeModal(
                    driveModal
                );

            }
        );

    }


    if (closeTimeline) {

        closeTimeline.addEventListener(
            "click",
            () => {

                closeModal(
                    timelineModal
                );

            }
        );

    }


    document
        .querySelectorAll(
            ".overview-modal-overlay"
        )
        .forEach(
            overlay => {

                overlay.addEventListener(
                    "click",
                    () => {

                        closeModal(
                            overlay.closest(
                                ".overview-modal"
                            )
                        );

                    }
                );

            }
        );


    document.addEventListener(
        "keydown",
        event => {

            if (
                event.key ===
                "Escape"
            ) {

                document
                    .querySelectorAll(
                        ".overview-modal.show"
                    )
                    .forEach(
                        modal => {

                            closeModal(
                                modal
                            );

                        }
                    );

            }

        }
    );

}


/* =========================================================
   OPEN MODAL
========================================================= */

function openModal(
    modal
) {

    if (!modal) return;


    modal.classList.add(
        "show"
    );


    document.body.style.overflow =
        "hidden";

}


/* =========================================================
   CLOSE MODAL
========================================================= */

function closeModal(
    modal
) {

    if (!modal) return;


    modal.classList.remove(
        "show"
    );


    /*
     * Don't unlock body if another modal
     * is still open.
     */

    const anotherModal =
        document.querySelector(
            ".overview-modal.show"
        );


    if (!anotherModal) {

        document.body.style.overflow =
            "";

    }

}


/* =========================================================
   BUTTONS
========================================================= */

function initializeButtons() {

    const refresh =
        document.getElementById(
            "overviewRefreshBtn"
        );


    if (refresh) {

        refresh.addEventListener(
            "click",
            loadPlacementOverview
        );

    }


    const addDrive =
        document.getElementById(
            "addDriveBtn"
        );


    if (addDrive) {

        addDrive.addEventListener(
            "click",
            () => {

                window.location.href =
                    "/admin/placement-drives";

            }
        );

    }

}


/* =========================================================
   THEME OBSERVER
========================================================= */

function initializeThemeObserver() {

    if (
        typeof MutationObserver ===
        "undefined"
    ) {

        return;

    }


    const observer =
        new MutationObserver(
            mutations => {

                let changed = false;


                mutations.forEach(
                    mutation => {

                        if (
                            mutation.attributeName ===
                            "class"
                        ) {

                            changed = true;

                        }

                    }
                );


                if (changed) {

                    refreshCharts();

                }

            }
        );


    observer.observe(
        document.documentElement,
        {
            attributes: true,

            attributeFilter: [
                "class"
            ]

        }
    );

}


/* =========================================================
   REFRESH CHARTS
========================================================= */

function refreshCharts() {

    if (placementTrendChart) {

        placementTrendChart.options
            .scales
            .x
            .ticks
            .color =
                getChartTextColor();


        placementTrendChart.options
            .scales
            .y
            .ticks
            .color =
                getChartTextColor();


        placementTrendChart.options
            .scales
            .y
            .grid
            .color =
                getChartGridColor();


        placementTrendChart.update(
            "none"
        );

    }


    if (branchPlacementChart) {

        branchPlacementChart.update(
            "none"
        );

    }

}


/* =========================================================
   DESTROY TREND CHART
========================================================= */

function destroyTrendChart() {

    if (
        placementTrendChart
    ) {

        placementTrendChart.destroy();

        placementTrendChart =
            null;

    }

}


/* =========================================================
   DESTROY BRANCH CHART
========================================================= */

function destroyBranchChart() {

    if (
        branchPlacementChart
    ) {

        branchPlacementChart.destroy();

        branchPlacementChart =
            null;

    }

}


/* =========================================================
   STATUS NORMALIZATION
========================================================= */

function normalizeStatus(
    value
) {

    if (!value) {

        return "SCHEDULED";

    }


    return String(
        value
    )
    .trim()
    .toUpperCase();

}


/* =========================================================
   BACKEND STATUS
========================================================= */

function getBackendDriveStatus(
    value
) {

    const status =
        String(
            value || ""
        )
        .trim()
        .toUpperCase();


    switch (status) {

        case "UPCOMING":
            return "OPEN";

        case "SCHEDULED":
            return "OPEN";

        case "ONGOING":
            return "OPEN";

        case "COMPLETED":
            return "COMPLETED";

        case "CANCELLED":
            return "CANCELLED";

        default:
            return status;

    }

}


/* =========================================================
   DISPLAY STATUS
========================================================= */

function formatDisplayStatus(
    value
) {

    const status =
        normalizeStatus(
            value
        );


    switch (status) {

        case "DRAFT":
            return "Draft";

        case "OPEN":
            return "Open";

        case "ONGOING":
            return "Ongoing";

        case "CLOSED":
            return "Closed";

        case "COMPLETED":
            return "Completed";

        case "CANCELLED":
            return "Cancelled";

        case "UPCOMING":
            return "Upcoming";

        case "SCHEDULED":
            return "Scheduled";

        default:

            return (
                status.charAt(0) +
                status
                    .slice(1)
                    .toLowerCase()
            );

    }

}


/* =========================================================
   RESULT STATUS
========================================================= */

function formatResultStatus(
    value
) {

    const status =
        normalizeStatus(
            value
        );


    switch (status) {

        case "PASSED":
            return "Passed";

        case "FAILED":
            return "Failed";

        case "ABSENT":
            return "Absent";

        case "DISQUALIFIED":
            return "Disqualified";

        case "ON_HOLD":
            return "On Hold";

        case "PENDING":
            return "Pending";

        case "SCHEDULED":
            return "Scheduled";

        case "SELECTED":
            return "Selected";

        case "REJECTED":
            return "Rejected";

        case "APPLIED":
            return "Applied";

        case "SHORTLISTED":
            return "Shortlisted";

        case "CANCELLED":
            return "Cancelled";

        default:

            return (
                status.charAt(0) +
                status
                    .slice(1)
                    .toLowerCase()
            );

    }

}


/* =========================================================
   DRIVE STATUS CLASS
========================================================= */

function getStatusClass(
    status
) {

    switch (
        normalizeStatus(status)
    ) {

        case "UPCOMING":

            return "status-upcoming";


        case "OPEN":
        case "SCHEDULED":

            return "status-scheduled";


        case "ONGOING":

            return "status-ongoing";


        case "COMPLETED":
        case "CLOSED":

            return "status-completed";


        case "CANCELLED":

            return "status-cancelled";


        default:

            return "status-scheduled";

    }

}


/* =========================================================
   RESULT CLASS
========================================================= */

function getResultClass(
    status
) {

    switch (
        normalizeStatus(status)
    ) {

        case "PASSED":
        case "SELECTED":

            return "result-cleared";


        case "FAILED":
        case "REJECTED":
        case "DISQUALIFIED":

            return "result-rejected";


        case "ABSENT":

            return "result-absent";


        case "ON_HOLD":
        case "PENDING":
        case "APPLIED":
        case "SHORTLISTED":
        case "SCHEDULED":

            return "result-pending";


        default:

            return "result-pending";

    }

}


/* =========================================================
   RESULT COUNT
========================================================= */

function updateResultCount(
    count
) {

    const element =
        document.getElementById(
            "driveResultCount"
        );


    if (!element) return;


    element.textContent =
        "Showing " +
        formatNumber(count) +
        " results";

}


/* =========================================================
   LOADING STATE
========================================================= */

function setLoading(
    loading
) {

    const refresh =
        document.getElementById(
            "overviewRefreshBtn"
        );


    if (!refresh) return;


    refresh.disabled =
        loading;


    if (loading) {

        refresh.innerHTML = `

            <i
                class="
                    fa-solid
                    fa-spinner
                    fa-spin
                "
            ></i>

            Loading

        `;

    } else {

        refresh.innerHTML = `

            <i
                class="
                    fa-solid
                    fa-rotate
                "
            ></i>

            Refresh

        `;

    }

}


/* =========================================================
   PAGE ERROR
========================================================= */

function showPageError(
    message
) {

    console.error(
        "Placement Overview:",
        message
    );

}


/* =========================================================
   EMPTY STATE
========================================================= */

function showEmptyState() {

    const tbody =
        document.getElementById(
            "placementDrivesTableBody"
        );


    if (!tbody) return;


    tbody.innerHTML = `

        <tr>

            <td
                colspan="8"
                class="table-loading"
            >

                No placement drive data available.

            </td>

        </tr>

    `;


    updateResultCount(0);

}


/* =========================================================
   GET NUMBER
========================================================= */

function toNumber(
    value
) {

    if (
        value === null ||
        value === undefined ||
        value === ""
    ) {

        return 0;

    }


    const number =
        Number(value);


    return Number.isFinite(
        number
    )
        ? number
        : 0;

}


/* =========================================================
   FORMAT NUMBER
========================================================= */

function formatNumber(
    value
) {

    return toNumber(
        value
    ).toLocaleString(
        "en-IN"
    );

}


/* =========================================================
   FORMAT DATE
========================================================= */

function formatDate(
    value
) {

    if (!value) {

        return "—";

    }


    /*
     * Handle YYYY-MM-DD directly
     * to avoid timezone shifting.
     */

    const stringValue =
        String(value);


    if (
        /^\d{4}-\d{2}-\d{2}$/
            .test(
                stringValue
            )
    ) {

        const parts =
            stringValue.split(
                "-"
            );


        const date =
            new Date(
                Number(parts[0]),
                Number(parts[1]) - 1,
                Number(parts[2])
            );


        return date.toLocaleDateString(
            "en-IN",
            {
                day: "2-digit",
                month: "short",
                year: "numeric"
            }
        );

    }


    const date =
        new Date(
            value
        );


    if (
        Number.isNaN(
            date.getTime()
        )
    ) {

        return stringValue;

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


/* =========================================================
   GET VALUE
========================================================= */

function getValue(
    id
) {

    const element =
        document.getElementById(
            id
        );


    return element
        ? element.value
        : "";

}


/* =========================================================
   SET VALUE
========================================================= */

function setValue(
    id,
    value
) {

    const element =
        document.getElementById(
            id
        );


    if (element) {

        element.value =
            value;

    }

}


/* =========================================================
   SET TEXT
========================================================= */

function setText(
    id,
    value
) {

    const element =
        document.getElementById(
            id
        );


    if (element) {

        element.textContent =
            value ??
            "—";

    }

}


/* =========================================================
   CHART TEXT COLOR
========================================================= */

function getChartTextColor() {

    return document.documentElement
        .classList
        .contains(
            "light-mode"
        )

        ? "#6b7280"

        : "#9ca3af";

}


/* =========================================================
   CHART GRID COLOR
========================================================= */

function getChartGridColor() {

    return document.documentElement
        .classList
        .contains(
            "light-mode"
        )

        ? "rgba(107,114,128,.12)"

        : "rgba(156,163,175,.10)";

}


/* =========================================================
   ESCAPE HTML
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


    return String(
        value
    )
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