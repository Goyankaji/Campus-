/* =========================================================
   CAMPUS ADMIN
   STUDENT MANAGEMENT
========================================================= */

document.addEventListener("DOMContentLoaded", function () {
    StudentManagement.init();
});


const StudentManagement = (() => {

    const state = {
        students: [],
        filters: {
            campus_id: "",
            course_id: "",
            branch_id: "",
            section_id: "",
            session_id: "",
            status: "",
            placement_status: "",
            search: ""
        },
        page: 1,
        perPage: 10,
        total: 0,
        totalPages: 1,
        loading: false,
        editingStudentId: null
    };


    /* =====================================================
       INITIALIZE
    ===================================================== */

    function init() {

        bindEvents();

        setInitialUI();

        loadInitialFilters();

        loadStudents();

    }


    /* =====================================================
       API HELPER
    ===================================================== */

    async function api(url, options = {}) {

        const config = {
            ...options,
            headers: {
                "Content-Type": "application/json",
                ...(options.headers || {})
            }
        };

        const response = await fetch(url, config);

        let data = {};

        try {
            data = await response.json();
        } catch (error) {
            data = {};
        }

        if (!response.ok) {

            throw new Error(
                data.message ||
                data.error ||
                `Request failed: ${response.status}`
            );

        }

        return data;
    }


    /* =====================================================
       INITIAL UI
    ===================================================== */

    function setInitialUI() {

        setText("totalStudents", "0");
        setText("placedStudents", "0");
        setText("placementRate", "Placement rate");
        setText("eligibleStudents", "0");
        setText("notPlacedStudents", "0");
        setText("activeSections", "0");
        setText("activeStudents", "0");

        setText("studentShowingFrom", "0");
        setText("studentShowingTo", "0");
        setText("studentTotalRecords", "0");

    }


    /* =====================================================
       EVENT BINDING
    ===================================================== */

    function bindEvents() {

        /* -------------------------------------------------
           FILTERS
        ------------------------------------------------- */

        const campus = document.getElementById("studentCampus");

        if (campus) {

            campus.addEventListener("change", async function () {

                const campusId = this.value;

                state.filters.campus_id = campusId;
                state.filters.course_id = "";
                state.filters.branch_id = "";
                state.filters.section_id = "";

                await loadCourses(campusId);
                await loadSessions(campusId);

                resetSelect(
                    "studentBranch",
                    "All Branches"
                );

                resetSelect(
                    "studentSection",
                    "All Sections"
                );

                state.page = 1;

                await loadStudents();

            });

        }


        const course = document.getElementById("studentCourse");

        if (course) {

            course.addEventListener("change", async function () {

                const courseId = this.value;

                state.filters.course_id = courseId;
                state.filters.branch_id = "";
                state.filters.section_id = "";

                await loadBranches(courseId);

                resetSelect(
                    "studentSection",
                    "All Sections"
                );

                state.page = 1;

                await loadStudents();

            });

        }


        const branch = document.getElementById("studentBranch");

        if (branch) {

            branch.addEventListener("change", async function () {

                const branchId = this.value;

                state.filters.branch_id = branchId;
                state.filters.section_id = "";

                await loadSections();

                state.page = 1;

                await loadStudents();

            });

        }


        const section = document.getElementById("studentSection");

        if (section) {

            section.addEventListener("change", function () {

                state.filters.section_id = this.value;

                state.page = 1;

                loadStudents();

            });

        }


        const session = document.getElementById("studentSession");

        if (session) {

            session.addEventListener("change", async function () {

                state.filters.session_id = this.value;

                await loadSections();

                state.page = 1;

                await loadStudents();

            });

        }


        const status = document.getElementById("studentStatus");

        if (status) {

            status.addEventListener("change", function () {

                state.filters.status = this.value;

                state.page = 1;

                loadStudents();

            });

        }


        const placementStatus =
            document.getElementById("studentPlacementStatus");

        if (placementStatus) {

            placementStatus.addEventListener(
                "change",
                function () {

                    state.filters.placement_status = this.value;

                    state.page = 1;

                    loadStudents();

                }
            );

        }


        /* -------------------------------------------------
           SEARCH
        ------------------------------------------------- */

        const searchInput =
            document.getElementById("studentSearch");

        if (searchInput) {

            let searchTimer = null;

            searchInput.addEventListener(
                "input",
                function () {

                    clearTimeout(searchTimer);

                    searchTimer = setTimeout(() => {

                        state.filters.search =
                            this.value.trim();

                        state.page = 1;

                        loadStudents();

                    }, 350);

                }
            );

        }


        /* -------------------------------------------------
           APPLY FILTERS
        ------------------------------------------------- */

        const applyButton =
            document.getElementById("applyStudentFilters");

        if (applyButton) {

            applyButton.addEventListener(
                "click",
                function () {

                    syncFiltersFromUI();

                    state.page = 1;

                    loadStudents();

                }
            );

        }


        /* -------------------------------------------------
           RESET FILTERS
        ------------------------------------------------- */

        const resetButton =
            document.getElementById("resetStudentFilters");

        if (resetButton) {

            resetButton.addEventListener(
                "click",
                async function () {

                    resetFilters();

                    await loadCourses("");

                    await loadSessions("");

                    resetSelect(
                        "studentBranch",
                        "All Branches"
                    );

                    resetSelect(
                        "studentSection",
                        "All Sections"
                    );

                    await loadStudents();

                }
            );

        }


        /* -------------------------------------------------
           REFRESH
        ------------------------------------------------- */

        const refreshButton =
            document.getElementById("refreshStudentsBtn");

        if (refreshButton) {

            refreshButton.addEventListener(
                "click",
                function () {

                    loadStudents();

                }
            );

        }


        /* -------------------------------------------------
           ADD STUDENT
        ------------------------------------------------- */

        const addButton =
            document.getElementById("addStudentBtn");

        if (addButton) {

            addButton.addEventListener(
                "click",
                function () {

                    openStudentForm();

                }
            );

        }


        const toolbarAdd =
            document.getElementById("toolbarAddStudent");

        if (toolbarAdd) {

            toolbarAdd.addEventListener(
                "click",
                function () {

                    openStudentForm();

                }
            );

        }


        /* -------------------------------------------------
           STUDENT FORM
        ------------------------------------------------- */

        const studentForm =
            document.getElementById("studentForm");

        if (studentForm) {

            studentForm.addEventListener(
                "submit",
                async function (event) {

                    event.preventDefault();

                    await saveStudent();

                }
            );

        }


        const closeStudentForm =
            document.getElementById("closeStudentForm");

        if (closeStudentForm) {

            closeStudentForm.addEventListener(
                "click",
                closeStudentModal
            );

        }


        const cancelStudentForm =
            document.getElementById("cancelStudentForm");

        if (cancelStudentForm) {

            cancelStudentForm.addEventListener(
                "click",
                closeStudentModal
            );

        }


        /* -------------------------------------------------
           IMPORT
        ------------------------------------------------- */

        const importButton =
            document.getElementById("importStudentsBtn");

        if (importButton) {

            importButton.addEventListener(
                "click",
                openImportModal
            );

        }


        const toolbarImport =
            document.getElementById("toolbarImportStudent");

        if (toolbarImport) {

            toolbarImport.addEventListener(
                "click",
                openImportModal
            );

        }


        const closeImport =
            document.getElementById("closeImportModal");

        if (closeImport) {

            closeImport.addEventListener(
                "click",
                closeImportModal
            );

        }


        const cancelImport =
            document.getElementById("cancelImport");

        if (cancelImport) {

            cancelImport.addEventListener(
                "click",
                closeImportModal
            );

        }


        const importFile =
            document.getElementById("studentImportFile");

        if (importFile) {

            importFile.addEventListener(
                "change",
                handleImportFile
            );

        }


        const startImport =
            document.getElementById("startStudentImport");

        if (startImport) {

            startImport.addEventListener(
                "click",
                startStudentImport
            );

        }


        const downloadTemplate =
            document.getElementById(
                "downloadStudentTemplate"
            );

        if (downloadTemplate) {

            downloadTemplate.addEventListener(
                "click",
                downloadStudentTemplate
            );

        }


        /* -------------------------------------------------
           SECTION MANAGEMENT
        ------------------------------------------------- */

        const manageSections =
            document.getElementById("manageSectionsBtn");

        if (manageSections) {

            manageSections.addEventListener(
                "click",
                openSectionManagement
            );

        }


        const closeSection =
            document.getElementById("closeSectionModal");

        if (closeSection) {

            closeSection.addEventListener(
                "click",
                closeSectionManagement
            );

        }


        const sectionForm =
            document.getElementById("sectionForm");

        if (sectionForm) {

            sectionForm.addEventListener(
                "submit",
                async function (event) {

                    event.preventDefault();

                    await createSection();

                }
            );

        }


        /* -------------------------------------------------
           PAGINATION
        ------------------------------------------------- */

        const previous =
            document.getElementById("prevStudentPage");

        if (previous) {

            previous.addEventListener(
                "click",
                function () {

                    if (state.page > 1) {

                        state.page--;

                        loadStudents();

                    }

                }
            );

        }


        const next =
            document.getElementById("nextStudentPage");

        if (next) {

            next.addEventListener(
                "click",
                function () {

                    if (state.page < state.totalPages) {

                        state.page++;

                        loadStudents();

                    }

                }
            );

        }


        /* -------------------------------------------------
           SELECT ALL
        ------------------------------------------------- */

        const selectAll =
            document.getElementById("selectAllStudents");

        if (selectAll) {

            selectAll.addEventListener(
                "change",
                function () {

                    const checked = this.checked;

                    document
                        .querySelectorAll(
                            ".student-row-checkbox"
                        )
                        .forEach(cb => {

                            cb.checked = checked;

                        });

                }
            );

        }


        /* -------------------------------------------------
           CLOSE DETAILS
        ------------------------------------------------- */

        document.addEventListener(
            "click",
            function (event) {

                const viewButton =
                    event.target.closest(
                        ".student-view-btn"
                    );

                if (viewButton) {

                    const studentId =
                        viewButton.dataset.studentId;

                    openStudentDetailsById(studentId);

                }


                const closeDetails =
                    event.target.closest(
                        ".details-close-btn"
                    );

                if (closeDetails) {

                    closeStudentDetails();

                }


                const overlay =
                    event.target.closest(
                        ".student-modal-overlay"
                    );

                if (
                    overlay &&
                    overlay.closest("#studentFormModal")
                ) {

                    closeStudentModal();

                }

            }
        );


        /* -------------------------------------------------
           ESC KEY
        ------------------------------------------------- */

        document.addEventListener(
            "keydown",
            function (event) {

                if (event.key !== "Escape") {
                    return;
                }

                closeStudentModal();

                closeImportModal();

                closeSectionManagement();

                closeStudentDetails();

            }
        );

    }


    /* =====================================================
       INITIAL FILTER LOAD
    ===================================================== */

    async function loadInitialFilters() {

        try {

            await loadCampuses();

            await loadCourses("");

            await loadSessions("");

        } catch (error) {

            console.error(
                "Initial filter load error:",
                error
            );

            showToast(
                error.message,
                "error"
            );

        }

    }


    /* =====================================================
       CAMPUSES
    ===================================================== */

    async function loadCampuses() {

        const result =
            await api(
                "/api/admin/campuses"
            );

        const campuses =
            result.data ||
            result.campuses ||
            [];

        populateSelect(
            "studentCampus",
            campuses,
            "All Campuses",
            "campus_id",
            "campus_name"
        );

        populateSelect(
            "formCampus",
            campuses,
            "Select Campus",
            "campus_id",
            "campus_name"
        );

        populateSelect(
            "sectionCampus",
            campuses,
            "Select Campus",
            "campus_id",
            "campus_name"
        );

    }


    /* =====================================================
       COURSES
    ===================================================== */

    async function loadCourses(campusId = "") {

        let url =
            "/api/admin/courses";

        if (campusId) {

            url +=
                "?campus_id=" +
                encodeURIComponent(campusId);

        }

        const result =
            await api(url);

        const courses =
            result.data ||
            result.courses ||
            [];

        populateSelect(
            "studentCourse",
            courses,
            "All Courses",
            "course_id",
            "course_name"
        );

        populateSelect(
            "formCourse",
            courses,
            "Select Course",
            "course_id",
            "course_name"
        );

        populateSelect(
            "sectionCourse",
            courses,
            "Select Course",
            "course_id",
            "course_name"
        );

    }


    /* =====================================================
       BRANCHES
    ===================================================== */

    async function loadBranches(courseId = "") {

        let url =
            "/api/admin/branches";

        if (courseId) {

            url +=
                "?course_id=" +
                encodeURIComponent(courseId);

        }

        const result =
            await api(url);

        const branches =
            result.data ||
            result.branches ||
            [];

        populateSelect(
            "studentBranch",
            branches,
            "All Branches",
            "branch_id",
            "branch_name"
        );

        populateSelect(
            "formBranch",
            branches,
            "Select Branch",
            "branch_id",
            "branch_name"
        );

        populateSelect(
            "sectionBranch",
            branches,
            "Select Branch",
            "branch_id",
            "branch_name"
        );

    }


    /* =====================================================
       SESSIONS
    ===================================================== */

    async function loadSessions(campusId = "") {

        let url =
            "/api/admin/academic-sessions";

        if (campusId) {

            url +=
                "?campus_id=" +
                encodeURIComponent(campusId);

        }

        const result =
            await api(url);

        const sessions =
            result.data ||
            result.sessions ||
            [];

        populateSelect(
            "studentSession",
            sessions,
            "All Sessions",
            "session_id",
            "session_name"
        );

        populateSelect(
            "formSession",
            sessions,
            "Select Session",
            "session_id",
            "session_name"
        );

        populateSelect(
            "sectionSession",
            sessions,
            "Select Session",
            "session_id",
            "session_name"
        );

    }


    /* =====================================================
       SECTIONS
    ===================================================== */

    async function loadSections() {

        const params =
            new URLSearchParams();

        const campusId =
            state.filters.campus_id;

        const courseId =
            state.filters.course_id;

        const branchId =
            state.filters.branch_id;

        const sessionId =
            state.filters.session_id;


        if (campusId) {
            params.set(
                "campus_id",
                campusId
            );
        }

        if (courseId) {
            params.set(
                "course_id",
                courseId
            );
        }

        if (branchId) {
            params.set(
                "branch_id",
                branchId
            );
        }

        if (sessionId) {
            params.set(
                "session_id",
                sessionId
            );
        }


        const query =
            params.toString();

        const url =
            query
                ? `/api/admin/sections?${query}`
                : "/api/admin/sections";


        const result =
            await api(url);

        const sections =
            result.data ||
            result.sections ||
            [];


        populateSelect(
            "studentSection",
            sections,
            "All Sections",
            "section_id",
            "section_name"
        );


        populateSelect(
            "formSection",
            sections,
            "Select Section",
            "section_id",
            "section_name"
        );

    }


    /* =====================================================
       LOAD STUDENTS
    ===================================================== */

    async function loadStudents() {

        if (state.loading) {
            return;
        }

        state.loading = true;

        showLoading(true);

        try {

            syncFiltersFromUI();

            const params =
                new URLSearchParams();


            Object.entries(
                state.filters
            ).forEach(
                ([key, value]) => {

                    if (
                        value !== null &&
                        value !== undefined &&
                        value !== ""
                    ) {

                        params.set(
                            key,
                            value
                        );

                    }

                }
            );


            params.set(
                "page",
                state.page
            );

            params.set(
                "per_page",
                state.perPage
            );


            const url =
                `/api/admin/students?${params.toString()}`;


            console.log(
                "Student API:",
                url
            );


            const result =
                await api(url);


            state.students =
                result.data ||
                result.students ||
                [];


            state.total =
                Number(
                    result.total ??
                    result.count ??
                    state.students.length
                );


            state.totalPages =
                Number(
                    result.total_pages ??
                    Math.max(
                        1,
                        Math.ceil(
                            state.total /
                            state.perPage
                        )
                    )
                );


            renderStudents();

            updateStats(result);

            renderPagination();

            updateRecordInfo();


        } catch (error) {

            console.error(
                "Student loading error:",
                error
            );

            state.students = [];

            state.total = 0;

            state.totalPages = 1;

            renderStudents();

            updateStats({});

            renderPagination();

            updateRecordInfo();

            showToast(
                error.message ||
                "Unable to load students",
                "error"
            );

        } finally {

            state.loading = false;

            showLoading(false);

        }

    }


    /* =====================================================
       RENDER STUDENTS
    ===================================================== */

    function renderStudents() {

        const tbody =
            document.getElementById(
                "studentsTableBody"
            );

        const empty =
            document.getElementById(
                "studentsEmpty"
            );


        if (!tbody) {
            return;
        }


        tbody.innerHTML = "";


        if (!state.students.length) {

            if (empty) {
                empty.hidden = false;
            }

            return;

        }


        if (empty) {
            empty.hidden = true;
        }


        state.students.forEach(
            (student, index) => {

                tbody.insertAdjacentHTML(
                    "beforeend",
                    buildStudentRow(
                        student,
                        index
                    )
                );

            }
        );

    }


    /* =====================================================
       STUDENT ROW
    ===================================================== */

    function buildStudentRow(
        student,
        index
    ) {

        const serial =
            (
                (state.page - 1) *
                state.perPage
            ) +
            index +
            1;


        const studentName =
            student.student_name ||
            [
                student.first_name,
                student.middle_name,
                student.last_name
            ]
                .filter(Boolean)
                .join(" ") ||
            "—";


        const rollNo =
            student.roll_no ||
            "—";


        const campus =
            student.campus_name ||
            student.campus_code ||
            "—";


        const branch =
            student.branch_name ||
            student.branch_code ||
            "—";


        const section =
            student.section_name ||
            "—";


        const session =
            student.session_name ||
            "—";


        const placed =
            isStudentPlaced(student);


        const studentStatus =
            student.status ||
            student.student_status ||
            "ACTIVE";


        return `
            <tr>

                <td class="checkbox-col">

                    <input
                        type="checkbox"
                        class="student-row-checkbox"
                        value="${escapeHtml(
                            student.student_id || ""
                        )}"
                    >

                </td>


                <td>
                    ${serial}
                </td>


                <td>

                    <div class="student-name-cell">

                        <div class="student-avatar">
                            ${escapeHtml(
                                getInitials(studentName)
                            )}
                        </div>

                        <div>

                            <strong>
                                ${escapeHtml(studentName)}
                            </strong>

                            <span>
                                ${escapeHtml(
                                    student.registration_no ||
                                    "No registration no"
                                )}
                            </span>

                        </div>

                    </div>

                </td>


                <td>
                    ${escapeHtml(rollNo)}
                </td>


                <td>
                    ${escapeHtml(campus)}
                </td>


                <td>
                    ${escapeHtml(branch)}
                </td>


                <td>
                    ${escapeHtml(section)}
                </td>


                <td>
                    ${escapeHtml(session)}
                </td>


                <td>

                    <span class="
                        student-status-badge
                        ${placed
                            ? "placed"
                            : "not-placed"}
                    ">

                        ${placed
                            ? "Placed"
                            : "Not Placed"}

                    </span>

                </td>


                <td>

                    <span class="
                        student-status-badge
                        ${String(
                            studentStatus
                        ).toLowerCase()}
                    ">

                        ${escapeHtml(
                            formatStatus(
                                studentStatus
                            )
                        )}

                    </span>

                </td>


                <td class="student-action-cell">

                    <button
                        type="button"
                        class="student-view-btn"
                        data-student-id="${escapeHtml(
                            student.student_id || ""
                        )}"
                        title="View Student Details"
                    >

                        <i class="fas fa-eye"></i>

                        <span>
                            View
                        </span>

                    </button>

                </td>

            </tr>
        `;

    }


    /* =====================================================
       STATS
    ===================================================== */

    function updateStats(result) {

        const stats =
            result.stats ||
            result.summary ||
            {};


        const total =
            Number(
                stats.total_students ??
                result.total ??
                state.total ??
                0
            );


        let placed =
            Number(
                stats.placed_students ??
                stats.placed ??
                0
            );


        if (
            stats.placed_students === undefined &&
            stats.placed === undefined
        ) {

            placed =
                state.students.filter(
                    isStudentPlaced
                ).length;

        }


        const active =
            Number(
                stats.active_students ??
                state.students.filter(
                    student =>
                        String(
                            student.status ||
                            ""
                        ).toUpperCase() === "ACTIVE"
                ).length
            );


        const sections =
            Number(
                stats.active_sections ??
                new Set(
                    state.students
                        .map(
                            s =>
                                s.section_id
                        )
                        .filter(Boolean)
                ).size
            );


        const notPlaced =
            Math.max(
                0,
                total - placed
            );


        const rate =
            total > 0
                ? (
                    placed /
                    total *
                    100
                ).toFixed(1)
                : "0.0";


        setText(
            "totalStudents",
            total
        );

        setText(
            "placedStudents",
            placed
        );

        setText(
            "placementRate",
            `${rate}% placement rate`
        );

        setText(
            "notPlacedStudents",
            notPlaced
        );

        setText(
            "activeStudents",
            active
        );

        setText(
            "activeSections",
            sections
        );


        /* Eligibility is not directly returned
           by current API, so don't fake a value. */

        if (
            stats.eligible_students !== undefined
        ) {

            setText(
                "eligibleStudents",
                stats.eligible_students
            );

        } else {

            setText(
                "eligibleStudents",
                "—"
            );

        }

    }


    /* =====================================================
       STUDENT DETAILS
    ===================================================== */

    async function openStudentDetailsById(
        studentId
    ) {

        if (!studentId) {
            return;
        }


        let student =
            state.students.find(
                s =>
                    String(
                        s.student_id
                    ) ===
                    String(studentId)
            );


        if (!student) {

            try {

                const result =
                    await api(
                        `/api/admin/students/${encodeURIComponent(
                            studentId
                        )}`
                    );

                student =
                    result.data ||
                    result.student;

            } catch (error) {

                showToast(
                    error.message,
                    "error"
                );

                return;

            }

        }


        if (!student) {

            showToast(
                "Student not found",
                "error"
            );

            return;

        }


        renderStudentDetails(student);

    }


    function renderStudentDetails(student) {

        const panel =
            document.getElementById(
                "studentDetailsPanel"
            );


        if (!panel) {
            return;
        }


        const name =
            student.student_name ||
            [
                student.first_name,
                student.middle_name,
                student.last_name
            ]
                .filter(Boolean)
                .join(" ") ||
            "Student";


        const placed =
            isStudentPlaced(student);


        panel.innerHTML = `

            <div class="student-details-inner">

                <div class="details-header">

                    <div>

                        <span class="modal-eyebrow">
                            STUDENT DETAILS
                        </span>

                        <h2>
                            ${escapeHtml(name)}
                        </h2>

                    </div>

                    <button
                        type="button"
                        class="modal-close details-close-btn"
                    >
                        ×
                    </button>

                </div>


                <div class="details-status-row">

                    <span class="
                        student-status-badge
                        ${placed
                            ? "placed"
                            : "not-placed"}
                    ">

                        ${placed
                            ? "Placed"
                            : "Not Placed"}

                    </span>


                    <span class="
                        student-status-badge
                        ${String(
                            student.status ||
                            "ACTIVE"
                        ).toLowerCase()}
                    ">

                        ${escapeHtml(
                            formatStatus(
                                student.status ||
                                "ACTIVE"
                            )
                        )}

                    </span>

                </div>


                ${detailsSection(
                    "Basic Information",
                    [
                        [
                            "Registration No",
                            student.registration_no
                        ],
                        [
                            "Enrollment No",
                            student.enrollment_no
                        ],
                        [
                            "Roll No",
                            student.roll_no
                        ],
                        [
                            "Gender",
                            student.gender
                        ]
                    ]
                )}


                ${detailsSection(
                    "Academic Information",
                    [
                        [
                            "Campus",
                            student.campus_name ||
                            student.campus_code
                        ],
                        [
                            "Course",
                            student.course_name ||
                            student.course_code
                        ],
                        [
                            "Branch",
                            student.branch_name ||
                            student.branch_code
                        ],
                        [
                            "Section",
                            student.section_name
                        ],
                        [
                            "Academic Session",
                            student.session_name
                        ],
                        [
                            "CGPA",
                            student.cgpa
                        ],
                        [
                            "Backlogs",
                            student.backlogs
                        ],
                        [
                            "Student Status",
                            student.student_status
                        ]
                    ]
                )}


                ${detailsSection(
                    "Contact Information",
                    [
                        [
                            "Email",
                            student.email
                        ],
                        [
                            "Phone",
                            student.phone
                        ],
                        [
                            "Address",
                            student.address
                        ]
                    ]
                )}

            </div>

        `;


        panel.classList.add("open");

    }


    function detailsSection(
        title,
        items
    ) {

        return `

            <section class="details-section">

                <h3>
                    ${escapeHtml(title)}
                </h3>


                <div class="details-grid">

                    ${items
                        .map(
                            item => `

                                <div class="detail-item">

                                    <span>
                                        ${escapeHtml(
                                            item[0]
                                        )}
                                    </span>

                                    <strong>
                                        ${escapeHtml(
                                            item[1] ??
                                            "—"
                                        )}
                                    </strong>

                                </div>

                            `
                        )
                        .join("")}

                </div>

            </section>

        `;

    }


    function closeStudentDetails() {

        const panel =
            document.getElementById(
                "studentDetailsPanel"
            );

        if (panel) {

            panel.classList.remove(
                "open"
            );

        }

    }


    /* =====================================================
       ADD / EDIT STUDENT
    ===================================================== */

    async function openStudentForm(
        student = null
    ) {

        state.editingStudentId =
            student
                ? student.student_id
                : null;


        const modal =
            document.getElementById(
                "studentFormModal"
            );


        const title =
            document.getElementById(
                "studentFormTitle"
            );


        const form =
            document.getElementById(
                "studentForm"
            );


        if (!modal || !form) {
            return;
        }


        form.reset();


        const studentId =
            document.getElementById(
                "studentId"
            );

        if (studentId) {
            studentId.value =
                student?.student_id || "";
        }


        if (title) {

            title.textContent =
                student
                    ? "Edit Student"
                    : "Add Student";

        }


        await loadCampuses();

        await loadCourses("");

        await loadSessions("");


        if (student) {

            fillStudentForm(student);

        } else {

            setValue(
                "formStudentStatus",
                "ACTIVE"
            );

            setValue(
                "backlogs",
                "0"
            );

        }


        showModal(
            "studentFormModal"
        );

    }


    async function prepareEditStudent(
        studentId
    ) {

        try {

            const result =
                await api(
                    `/api/admin/students/${encodeURIComponent(
                        studentId
                    )}`
                );


            const student =
                result.data ||
                result.student;


            if (!student) {

                throw new Error(
                    "Student not found"
                );

            }


            await openStudentForm(
                student
            );

        } catch (error) {

            showToast(
                error.message,
                "error"
            );

        }

    }


    function fillStudentForm(
        student
    ) {

        const fields = {

            firstName:
                student.first_name,

            middleName:
                student.middle_name,

            lastName:
                student.last_name,

            studentName:
                student.student_name,

            registrationNo:
                student.registration_no,

            enrollmentNo:
                student.enrollment_no,

            rollNo:
                student.roll_no,

            gender:
                student.gender,

            formCampus:
                student.campus_id,

            formCourse:
                student.course_id,

            formBranch:
                student.branch_id,

            formSection:
                student.section_id,

            formSession:
                student.session_id,

            cgpa:
                student.cgpa,

            backlogs:
                student.backlogs ?? 0,

            formStudentStatus:
                student.student_status ||
                "ACTIVE",

            email:
                student.email,

            phone:
                student.phone,

            address:
                student.address

        };


        Object.entries(fields)
            .forEach(
                ([id, value]) => {

                    setValue(
                        id,
                        value ?? ""
                    );

                }
            );

    }


    async function saveStudent() {

        const form =
            document.getElementById(
                "studentForm"
            );


        if (!form) {
            return;
        }


        const data = {

            first_name:
                getValue("firstName"),

            middle_name:
                getValue("middleName"),

            last_name:
                getValue("lastName"),

            student_name:
                getValue("studentName"),

            registration_no:
                getValue("registrationNo"),

            enrollment_no:
                getValue("enrollmentNo"),

            roll_no:
                getValue("rollNo"),

            gender:
                getValue("gender"),

            campus_id:
                getValue("formCampus"),

            course_id:
                getValue("formCourse"),

            branch_id:
                getValue("formBranch") ||
                null,

            section_id:
                getValue("formSection") ||
                null,

            session_id:
                getValue("formSession"),

            cgpa:
                getValue("cgpa") ||
                null,

            backlogs:
                getValue("backlogs") ||
                0,

            student_status:
                getValue(
                    "formStudentStatus"
                ),

            status:
                "ACTIVE",

            email:
                getValue("email"),

            phone:
                getValue("phone"),

            address:
                getValue("address")

        };


        if (
            !data.first_name ||
            !data.student_name ||
            !data.registration_no ||
            !data.enrollment_no ||
            !data.campus_id ||
            !data.course_id ||
            !data.session_id
        ) {

            showToast(
                "Please fill all required fields",
                "error"
            );

            return;

        }


        const submitButton =
            form.querySelector(
                'button[type="submit"]'
            );


        if (submitButton) {

            submitButton.disabled = true;

            submitButton.textContent =
                "Saving...";

        }


        try {

            let result;


            if (
                state.editingStudentId
            ) {

                result =
                    await api(
                        `/api/admin/students/${encodeURIComponent(
                            state.editingStudentId
                        )}`,
                        {
                            method: "PUT",
                            body: JSON.stringify(data)
                        }
                    );

            } else {

                result =
                    await api(
                        "/api/admin/students",
                        {
                            method: "POST",
                            body: JSON.stringify(data)
                        }
                    );

            }


            showToast(
                result.message ||
                (
                    state.editingStudentId
                        ? "Student updated successfully"
                        : "Student created successfully"
                ),
                "success"
            );


            closeStudentModal();

            await loadStudents();

        } catch (error) {

            console.error(
                "Save student error:",
                error
            );

            showToast(
                error.message ||
                "Unable to save student",
                "error"
            );

        } finally {

            if (submitButton) {

                submitButton.disabled =
                    false;

                submitButton.textContent =
                    "Save Student";

            }

        }

    }


    function closeStudentModal() {

        hideModal(
            "studentFormModal"
        );

        state.editingStudentId =
            null;

    }


    /* =====================================================
       IMPORT
    ===================================================== */

    function openImportModal() {

        resetImportUI();

        showModal(
            "importStudentModal"
        );

    }


    function closeImportModal() {

        hideModal(
            "importStudentModal"
        );

        resetImportUI();

    }


    function resetImportUI() {

        const file =
            document.getElementById(
                "studentImportFile"
            );

        const fileName =
            document.getElementById(
                "studentImportFileName"
            );

        const status =
            document.getElementById(
                "studentImportStatus"
            );


        if (file) {
            file.value = "";
        }

        if (fileName) {
            fileName.textContent =
                "Choose Excel File";
        }

        if (status) {

            status.style.display =
                "none";

            status.innerHTML = "";

        }

    }


    function handleImportFile(
        event
    ) {

        const file =
            event.target.files[0];


        if (!file) {
            return;
        }


        const fileName =
            file.name.toLowerCase();


        if (
            !fileName.endsWith(".xlsx")
        ) {

            showToast(
                "Please select an .xlsx Excel file",
                "error"
            );

            event.target.value = "";

            return;

        }


        const label =
            document.getElementById(
                "studentImportFileName"
            );


        if (label) {

            label.textContent =
                file.name;

        }

    }


    async function startStudentImport() {

    const fileInput = document.getElementById(
        "studentImportFile"
    );

    const file = fileInput?.files?.[0];

    if (!file) {

        showToast(
            "Please select an Excel file first",
            "error"
        );

        return;
    }

    const formData = new FormData();

    formData.append(
        "file",
        file
    );

    const button = document.getElementById(
        "startStudentImport"
    );

    if (button) {

        button.disabled = true;

        button.innerHTML =
            '<i class="fas fa-spinner fa-spin"></i> Importing...';
    }

    showImportStatus("Validating workbook before import...", "info");

    try {

        const previewResponse = await fetch("/api/admin/students/import-preview", {
            method: "POST",
            body: formData
        });
        const preview = await previewResponse.json();
        if (!previewResponse.ok || preview.success === false) {
            throw new Error(preview.message || "Workbook validation failed.");
        }
        if (preview.pce) {
            const details = (preview.invalid_rows || []).slice(0, 20).map(item =>
                `Row ${item.row}: ${(item.errors || []).join("; ")}`
            ).join("\n");
            const summary = `PCE preflight: ${preview.valid_count} valid, ${preview.invalid_count} invalid of ${preview.total_rows} rows.`;
            showImportStatus(`${summary}${details ? `\n${details}` : ""}`, preview.invalid_count ? "error" : "info");
            if (preview.blocking_errors?.length) {
                throw new Error(`${summary}\n${preview.blocking_errors.join("\n")}`);
            }
            if (!preview.valid_count) {
                throw new Error(`${summary}\nNo valid rows are available to import.`);
            }
            const omitted = preview.invalid_count > 20 ? `\n...and ${preview.invalid_count - 20} more rejected rows.` : "";
            if (!window.confirm(`${summary}\n\nOnly valid rows will be imported. Invalid rows will be rejected and listed in the result.\n\n${details}${omitted}\n\nContinue?`)) {
                return;
            }
            formData.append("confirm_pce_import", "yes");
        }

        showImportStatus("Uploading approved student records...", "info");

        const response = await fetch(
            "/api/admin/students/import",
            {
                method: "POST",
                body: formData
            }
        );

        const result = await response.json();

        console.log(
            "Student import response:",
            result
        );

        // =====================================================
        // SERVER ERROR
        // =====================================================

        if (!response.ok || result.success === false) {

            throw new Error(
                result.message ||
                result.error ||
                "Import failed"
            );
        }

        // =====================================================
        // IMPORT RESULT
        // =====================================================

        const imported =
            Number(result.imported || 0);

        const skipped =
            Number(result.skipped || 0);

        const errors =
            Array.isArray(result.errors)
                ? result.errors
                : [];

        // =====================================================
        // ALL SUCCESS
        // =====================================================

        if (
            imported > 0 &&
            skipped === 0
        ) {

            showImportStatus(
                `${imported} students imported successfully.`,
                "success"
            );

            showToast(
                `${imported} students imported successfully.`,
                "success"
            );
        }

        // =====================================================
        // PARTIAL / FAILED IMPORT
        // =====================================================

        else if (
            skipped > 0
        ) {

            let errorMessage =
                `${imported} students imported, ${skipped} skipped.`;

            if (errors.length > 0) {

                errorMessage += "\n\n";

                errors.forEach(
                    (item) => {

                        errorMessage +=
                            `Row ${item.row}: ${item.message}\n`;
                    }
                );
            }

            showImportStatus(
                errorMessage,
                "error"
            );

            showToast(
                `${imported} imported, ${skipped} skipped. Check the import message.`,
                "error"
            );

            console.error(
                "Student import row errors:",
                errors
            );
        }

        // =====================================================
        // ZERO IMPORT
        // =====================================================

        else {

            let errorMessage =
                "0 students imported.";

            if (errors.length > 0) {

                errorMessage += "\n\n";

                errors.forEach(
                    (item) => {

                        errorMessage +=
                            `Row ${item.row}: ${item.message}\n`;
                    }
                );
            }

            showImportStatus(
                errorMessage,
                "error"
            );

            showToast(
                "No students were imported. Check the row errors.",
                "error"
            );

            console.error(
                "Student import errors:",
                errors
            );
        }

        // =====================================================
        // RELOAD STUDENTS
        // =====================================================

        if (imported > 0) {

            await loadStudents();
        }

    } catch (error) {

        console.error(
            "Import error:",
            error
        );

        showImportStatus(
            error.message ||
            "Unable to import students.",
            "error"
        );

        showToast(
            error.message ||
            "Import failed",
            "error"
        );

    } finally {

        if (button) {

            button.disabled = false;

            button.innerHTML =
                '<i class="fas fa-upload"></i> Import Students';
        }
    }
}


function showImportStatus(
    message,
    type = "info"
) {

    const status = document.getElementById(
        "studentImportStatus"
    );

    if (!status) {
        return;
    }

    status.style.display = "block";

    status.className =
        `import-status ${type}`;

    status.textContent = message;
}


function downloadStudentTemplate() {

    window.location.href =
        "/api/admin/students/import-template";
}


    /* =====================================================
       SECTION MANAGEMENT
    ===================================================== */

    async function openSectionManagement() {

        showModal(
            "sectionManagementModal"
        );

        await loadSectionManagement();

    }


    function closeSectionManagement() {

        hideModal(
            "sectionManagementModal"
        );

    }


    async function loadSectionManagement() {

        try {

            const result =
                await api(
                    "/api/admin/sections"
                );


            const sections =
                result.data ||
                result.sections ||
                [];


            const list =
                document.getElementById(
                    "sectionList"
                );


            const count =
                document.getElementById(
                    "sectionCount"
                );


            if (count) {

                count.textContent =
                    `${sections.length} section${
                        sections.length === 1
                            ? ""
                            : "s"
                    }`;

            }


            if (!list) {
                return;
            }


            list.innerHTML = "";


            if (!sections.length) {

                list.innerHTML = `
                    <div class="section-empty">
                        No sections found.
                    </div>
                `;

                return;

            }


            sections.forEach(
                section => {

                    list.insertAdjacentHTML(
                        "beforeend",
                        `
                        <div
                            class="section-item"
                            data-section-id="${escapeHtml(
                                section.section_id
                            )}"
                        >

                            <div>

                                <strong>
                                    ${escapeHtml(
                                        section.section_name ||
                                        "—"
                                    )}
                                </strong>

                                <span>
                                    ${escapeHtml(
                                        section.branch_name ||
                                        ""
                                    )}
                                    •
                                    ${escapeHtml(
                                        section.session_name ||
                                        ""
                                    )}
                                </span>

                            </div>


                            <button
                                type="button"
                                class="section-delete-btn"
                                data-section-id="${escapeHtml(
                                    section.section_id
                                )}"
                                title="Delete Section"
                            >
                                ×
                            </button>

                        </div>
                        `
                    );

                }
            );


        } catch (error) {

            console.error(
                "Section load error:",
                error
            );

            showToast(
                error.message,
                "error"
            );

        }

    }


    async function createSection() {

        const campusId =
            getValue(
                "sectionCampus"
            );

        const courseId =
            getValue(
                "sectionCourse"
            );

        const branchId =
            getValue(
                "sectionBranch"
            );

        const sessionId =
            getValue(
                "sectionSession"
            );

        const sectionName =
            getValue(
                "sectionName"
            );


        if (
            !campusId ||
            !courseId ||
            !branchId ||
            !sessionId ||
            !sectionName
        ) {

            showToast(
                "Please fill all section fields",
                "error"
            );

            return;

        }


        try {

            /*
             * Your current backend may not yet expose
             * POST /api/admin/sections.
             *
             * If it does, this will create the section.
             */

            const result =
                await api(
                    "/api/admin/sections",
                    {
                        method: "POST",
                        body: JSON.stringify({
                            campus_id: campusId,
                            course_id: courseId,
                            branch_id: branchId,
                            session_id: sessionId,
                            section_name: sectionName
                        })
                    }
                );


            showToast(
                result.message ||
                "Section created successfully",
                "success"
            );


            document
                .getElementById(
                    "sectionForm"
                )
                ?.reset();


            await loadSectionManagement();

            await loadSections();


        } catch (error) {

            showToast(
                error.message ||
                "Unable to create section",
                "error"
            );

        }

    }


    /* =====================================================
       DELETE SECTION
    ===================================================== */

    document.addEventListener(
        "click",
        async function (event) {

            const button =
                event.target.closest(
                    ".section-delete-btn"
                );


            if (!button) {
                return;
            }


            const sectionId =
                button.dataset.sectionId;


            if (!sectionId) {
                return;
            }


            const confirmed =
                confirm(
                    "Are you sure you want to delete this section?"
                );


            if (!confirmed) {
                return;
            }


            try {

                const result =
                    await api(
                        `/api/admin/sections/${encodeURIComponent(
                            sectionId
                        )}`,
                        {
                            method: "DELETE"
                        }
                    );


                showToast(
                    result.message ||
                    "Section deleted successfully",
                    "success"
                );


                await loadSectionManagement();

                await loadSections();

                await loadStudents();


            } catch (error) {

                showToast(
                    error.message ||
                    "Unable to delete section",
                    "error"
                );

            }

        }
    );


    /* =====================================================
       FILTER SYNC
    ===================================================== */

    function syncFiltersFromUI() {

        state.filters.campus_id =
            getValue(
                "studentCampus"
            );

        state.filters.course_id =
            getValue(
                "studentCourse"
            );

        state.filters.branch_id =
            getValue(
                "studentBranch"
            );

        state.filters.section_id =
            getValue(
                "studentSection"
            );

        state.filters.session_id =
            getValue(
                "studentSession"
            );

        state.filters.status =
            getValue(
                "studentStatus"
            );

        state.filters.placement_status =
            getValue(
                "studentPlacementStatus"
            );

        state.filters.search =
            getValue(
                "studentSearch"
            ).trim();

    }


    function resetFilters() {

        state.filters = {

            campus_id: "",
            course_id: "",
            branch_id: "",
            section_id: "",
            session_id: "",
            status: "",
            placement_status: "",
            search: ""

        };


        [
            "studentCampus",
            "studentCourse",
            "studentBranch",
            "studentSection",
            "studentSession",
            "studentStatus",
            "studentPlacementStatus",
            "studentSearch"
        ]
            .forEach(
                id => {

                    const element =
                        document.getElementById(
                            id
                        );

                    if (element) {

                        element.value =
                            "";

                    }

                }
            );


        state.page = 1;

    }


    /* =====================================================
       PAGINATION
    ===================================================== */

    function renderPagination() {

        const container =
            document.getElementById(
                "studentPagination"
            );


        if (!container) {
            return;
        }


        container.innerHTML = "";


        const totalPages =
            Math.max(
                1,
                state.totalPages
            );


        const start =
            Math.max(
                1,
                state.page - 2
            );


        const end =
            Math.min(
                totalPages,
                start + 4
            );


        for (
            let page = start;
            page <= end;
            page++
        ) {

            const button =
                document.createElement(
                    "button"
                );


            button.type =
                "button";


            button.className =
                `pagination-page ${
                    page === state.page
                        ? "active"
                        : ""
                }`;


            button.textContent =
                page;


            button.addEventListener(
                "click",
                function () {

                    state.page =
                        page;

                    loadStudents();

                }
            );


            container.appendChild(
                button
            );

        }


        const previous =
            document.getElementById(
                "prevStudentPage"
            );


        const next =
            document.getElementById(
                "nextStudentPage"
            );


        if (previous) {

            previous.disabled =
                state.page <= 1;

        }


        if (next) {

            next.disabled =
                state.page >= totalPages;

        }

    }


    function updateRecordInfo() {

        const from =
            state.total === 0
                ? 0
                : (
                    (state.page - 1) *
                    state.perPage
                ) + 1;


        const to =
            Math.min(
                state.page *
                state.perPage,
                state.total
            );


        setText(
            "studentShowingFrom",
            from
        );

        setText(
            "studentShowingTo",
            to
        );

        setText(
            "studentTotalRecords",
            state.total
        );

    }


    /* =====================================================
       PLACEMENT DETECTION
    ===================================================== */

    function isStudentPlaced(
        student
    ) {

        if (
            student.is_placed === true ||
            student.is_placed === 1 ||
            student.placement_status === "PLACED"
        ) {

            return true;

        }


        if (
            student.placement_id ||
            student.company_id ||
            student.placement_company
        ) {

            return true;

        }


        return false;

    }


    /* =====================================================
       LOADING UI
    ===================================================== */

    function showLoading(
        loading
    ) {

        const loader =
            document.getElementById(
                "studentsLoading"
            );


        if (loader) {

            loader.hidden =
                !loading;

        }

    }


    /* =====================================================
       MODAL HELPERS
    ===================================================== */

    function showModal(
        id
    ) {

        const modal =
            document.getElementById(id);


        if (!modal) {
            return;
        }


        modal.hidden =
            false;


        modal.style.display =
            "flex";


        modal.classList.add(
            "open"
        );


        document.body.classList.add(
            "modal-open"
        );

    }


    function hideModal(
        id
    ) {

        const modal =
            document.getElementById(id);


        if (!modal) {
            return;
        }


        modal.classList.remove(
            "open"
        );


        modal.hidden =
            true;


        modal.style.display =
            "none";


        if (
            !document.querySelector(
                ".student-modal.open"
            )
        ) {

            document.body.classList.remove(
                "modal-open"
            );

        }

    }


    /* =====================================================
       SELECT HELPERS
    ===================================================== */

    function populateSelect(
        id,
        items,
        placeholder,
        valueKey,
        labelKey
    ) {

        const select =
            document.getElementById(id);


        if (!select) {
            return;
        }


        const currentValue =
            select.value;


        select.innerHTML = `
            <option value="">
                ${escapeHtml(
                    placeholder
                )}
            </option>
        `;


        items.forEach(
            item => {

                const option =
                    document.createElement(
                        "option"
                    );


                option.value =
                    item[valueKey] ?? "";


                option.textContent =
                    item[labelKey] ??
                    item.name ??
                    item[valueKey] ??
                    "";


                select.appendChild(
                    option
                );

            }
        );


        if (
            currentValue &&
            items.some(
                item =>
                    String(
                        item[valueKey]
                    ) ===
                    String(currentValue)
            )
        ) {

            select.value =
                currentValue;

        }

    }


    function resetSelect(
        id,
        placeholder
    ) {

        const select =
            document.getElementById(id);


        if (!select) {
            return;
        }


        select.innerHTML = `
            <option value="">
                ${escapeHtml(
                    placeholder
                )}
            </option>
        `;


        select.value = "";

    }


    /* =====================================================
       DOM HELPERS
    ===================================================== */

    function getValue(
        id
    ) {

        const element =
            document.getElementById(id);


        return element
            ? element.value
            : "";

    }


    function setValue(
        id,
        value
    ) {

        const element =
            document.getElementById(id);


        if (element) {

            element.value =
                value ?? "";

        }

    }


    function setText(
        id,
        value
    ) {

        const element =
            document.getElementById(id);


        if (element) {

            element.textContent =
                value ?? "";

        }

    }


    function getInitials(
        name
    ) {

        return String(name)
            .trim()
            .split(/\s+/)
            .slice(0, 2)
            .map(
                part =>
                    part.charAt(0)
            )
            .join("")
            .toUpperCase();

    }


    function formatStatus(
        status
    ) {

        return String(
            status || ""
        )
            .replaceAll(
                "_",
                " "
            )
            .toLowerCase()
            .replace(
                /\b\w/g,
                char =>
                    char.toUpperCase()
            );

    }


    function escapeHtml(
        value
    ) {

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


    /* =====================================================
       TOAST
    ===================================================== */

    function showToast(
        message,
        type = "info"
    ) {

        let toast =
            document.getElementById(
                "studentToast"
            );


        if (!toast) {

            toast =
                document.createElement(
                    "div"
                );

            toast.id =
                "studentToast";

            toast.className =
                "student-toast";

            document.body.appendChild(
                toast
            );

        }


        toast.className =
            `student-toast ${type}`;


        toast.textContent =
            message;


        requestAnimationFrame(
            () => {

                toast.classList.add(
                    "show"
                );

            }
        );


        clearTimeout(
            toast._timer
        );


        toast._timer =
            setTimeout(
                () => {

                    toast.classList.remove(
                        "show"
                    );

                },
                3500
            );

    }


    /* =====================================================
       PUBLIC
    ===================================================== */

    return {

        init,

        loadStudents,

        openStudentDetailsById,

        prepareEditStudent,

        openStudentForm,

        closeStudentModal,

        openImportModal,

        closeImportModal,

        openSectionManagement,

        closeSectionManagement

    };

})();


/* Keep the table positioned at its first column on initial load and page changes. */
document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".students-table-scroll").forEach(function (container) {
        container.scrollLeft = 0;
    });
});


/* Reset accidental page-level horizontal offset after layout/data rendering. */
(function () {
    function resetStudentHorizontalOffset() {
        window.scrollTo({ left: 0, top: window.scrollY, behavior: "auto" });
        document.documentElement.scrollLeft = 0;
        document.body.scrollLeft = 0;
        document.querySelectorAll(".students-table-scroll").forEach(function (el) {
            el.scrollLeft = 0;
        });
    }
    window.addEventListener("load", resetStudentHorizontalOffset);
    window.addEventListener("resize", resetStudentHorizontalOffset);
    setTimeout(resetStudentHorizontalOffset, 250);
})();
