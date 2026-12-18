/* =========================================================
   CAMPUS PLACEMENT MANAGEMENT SYSTEM
   LOGIN PAGE JS
   POORNIMA COLLEGE OF ENGINEERING
========================================================= */

document.addEventListener("DOMContentLoaded", function () {

    initializeTheme();
    initializePasswordToggle();
    initializeRememberMe();
    initializeLoginForm();
    initializeForgotPassword();

});


/* =========================================================
   1. THEME
========================================================= */

function initializeTheme() {

    const themeToggle = document.getElementById("themeToggle");

    const lightTheme = document.getElementById("lightTheme");
    const darkTheme = document.getElementById("darkTheme");

    if (!themeToggle) {
        return;
    }


    /* ---------------------------------------------
       Get saved theme
    --------------------------------------------- */

    let savedTheme = localStorage.getItem("campus-theme");

    if (!savedTheme) {

        savedTheme = "light";

        localStorage.setItem(
            "campus-theme",
            savedTheme
        );
    }


    applyTheme(savedTheme);


    /* ---------------------------------------------
       Theme toggle
    --------------------------------------------- */

    themeToggle.addEventListener("click", function () {

        const currentTheme =
            document.documentElement.classList.contains("dark-mode")
                ? "dark"
                : "light";

        const newTheme =
            currentTheme === "dark"
                ? "light"
                : "dark";

        applyTheme(newTheme);

        localStorage.setItem(
            "campus-theme",
            newTheme
        );

    });


    function applyTheme(theme) {

        document.documentElement.classList.remove(
            "light-mode",
            "dark-mode"
        );


        if (theme === "dark") {

            document.documentElement.classList.add(
                "dark-mode"
            );

            if (lightTheme) {
                lightTheme.classList.remove("active");
            }

            if (darkTheme) {
                darkTheme.classList.add("active");
            }

        } else {

            document.documentElement.classList.add(
                "light-mode"
            );

            if (darkTheme) {
                darkTheme.classList.remove("active");
            }

            if (lightTheme) {
                lightTheme.classList.add("active");
            }

        }

    }

}


/* =========================================================
   2. PASSWORD SHOW / HIDE
========================================================= */

function initializePasswordToggle() {

    const passwordInput =
        document.getElementById("password");

    const passwordToggle =
        document.getElementById("passwordToggle");

    const eyeOpen =
        document.getElementById("eyeOpen");

    const eyeClosed =
        document.getElementById("eyeClosed");


    if (
        !passwordInput ||
        !passwordToggle
    ) {
        return;
    }


    passwordToggle.addEventListener(
        "click",
        function () {

            const isPassword =
                passwordInput.type === "password";


            if (isPassword) {

                passwordInput.type = "text";

                passwordToggle.setAttribute(
                    "aria-label",
                    "Hide password"
                );

                if (eyeOpen) {
                    eyeOpen.style.display = "none";
                }

                if (eyeClosed) {
                    eyeClosed.style.display = "block";
                }

            } else {

                passwordInput.type = "password";

                passwordToggle.setAttribute(
                    "aria-label",
                    "Show password"
                );

                if (eyeOpen) {
                    eyeOpen.style.display = "block";
                }

                if (eyeClosed) {
                    eyeClosed.style.display = "none";
                }

            }

        }
    );

}


/* =========================================================
   3. REMEMBER ME
========================================================= */

function initializeRememberMe() {

    const usernameInput =
        document.getElementById("username");

    const rememberCheckbox =
        document.getElementById("remember");


    if (
        !usernameInput ||
        !rememberCheckbox
    ) {
        return;
    }


    /* ---------------------------------------------
       Load saved username
    --------------------------------------------- */

    const savedUsername =
        localStorage.getItem(
            "campus-remembered-username"
        );


    if (savedUsername) {

        usernameInput.value = savedUsername;

        rememberCheckbox.checked = true;

    }


    /* ---------------------------------------------
       Save/remove username
    --------------------------------------------- */

    rememberCheckbox.addEventListener(
        "change",
        function () {

            if (rememberCheckbox.checked) {

                const username =
                    usernameInput.value.trim();

                if (username) {

                    localStorage.setItem(
                        "campus-remembered-username",
                        username
                    );

                }

            } else {

                localStorage.removeItem(
                    "campus-remembered-username"
                );

            }

        }
    );


    /* ---------------------------------------------
       Update remembered username while typing
    --------------------------------------------- */

    usernameInput.addEventListener(
        "input",
        function () {

            if (!rememberCheckbox.checked) {
                return;
            }

            const username =
                usernameInput.value.trim();

            if (username) {

                localStorage.setItem(
                    "campus-remembered-username",
                    username
                );

            }

        }
    );

}


/* =========================================================
   4. LOGIN FORM
========================================================= */

function initializeLoginForm() {

    const form =
        document.getElementById("loginForm");

    const usernameInput =
        document.getElementById("username");

    const passwordInput =
        document.getElementById("password");

    const loginButton =
        document.getElementById("loginButton");


    if (!form) {
        return;
    }


    form.addEventListener(
        "submit",
        function (event) {

            /*
             * IMPORTANT:
             * Do NOT prevent the form submission.
             *
             * Flask will handle the POST request.
             */

            if (
                !usernameInput ||
                !passwordInput
            ) {
                return;
            }


            const username =
                usernameInput.value.trim();

            const password =
                passwordInput.value;


            /* -----------------------------------------
               Frontend validation
            ----------------------------------------- */

            if (!username) {

                event.preventDefault();

                showLoginError(
                    "Please enter your username or email."
                );

                usernameInput.focus();

                return;
            }


            if (!password) {

                event.preventDefault();

                showLoginError(
                    "Please enter your password."
                );

                passwordInput.focus();

                return;
            }


            /* -----------------------------------------
               Remember username
            ----------------------------------------- */

            const rememberCheckbox =
                document.getElementById("remember");


            if (
                rememberCheckbox &&
                rememberCheckbox.checked
            ) {

                localStorage.setItem(
                    "campus-remembered-username",
                    username
                );

            } else {

                localStorage.removeItem(
                    "campus-remembered-username"
                );

            }


            /* -----------------------------------------
               Loading state
            ----------------------------------------- */

            if (loginButton) {

                loginButton.classList.add(
                    "loading"
                );

                loginButton.disabled = true;

            }

        }
    );

}


/* =========================================================
   5. ERROR MESSAGE
========================================================= */

function showLoginError(message) {

    removeLoginError();


    const form =
        document.getElementById("loginForm");

    if (!form) {
        return;
    }


    const error =
        document.createElement("div");

    error.className = "login-error";

    error.setAttribute(
        "role",
        "alert"
    );

    error.textContent = message;


    form.insertBefore(
        error,
        form.firstChild
    );


    /* Automatically remove after 4 seconds */

    setTimeout(
        function () {

            if (error && error.parentNode) {

                error.remove();

            }

        },
        4000
    );

}


/* =========================================================
   6. REMOVE ERROR
========================================================= */

function removeLoginError() {

    const existingError =
        document.querySelector(
            ".login-error"
        );


    if (existingError) {

        existingError.remove();

    }

}


/* =========================================================
   7. FORGOT PASSWORD
========================================================= */

function initializeForgotPassword() {

    const forgotPassword =
        document.getElementById(
            "forgotPassword"
        );


    if (!forgotPassword) {
        return;
    }


    forgotPassword.addEventListener(
        "click",
        function (event) {

            /*
             * For now there is no password-reset
             * backend route.
             *
             * We will connect this later with
             * actual password reset functionality.
             */

            event.preventDefault();


            showForgotMessage();

        }
    );

}


/* =========================================================
   8. FORGOT PASSWORD MESSAGE
========================================================= */

function showForgotMessage() {

    removeForgotMessage();


    const loginCard =
        document.querySelector(
            ".login-card"
        );


    if (!loginCard) {
        return;
    }


    const message =
        document.createElement("div");

    message.className =
        "login-error";


    message.style.marginTop =
        "15px";

    message.style.marginBottom =
        "0";


    message.textContent =
        "Please contact the Training & Placement Cell to reset your password.";


    loginCard.appendChild(message);


    setTimeout(
        function () {

            if (
                message &&
                message.parentNode
            ) {

                message.remove();

            }

        },
        5000
    );

}


/* =========================================================
   9. REMOVE FORGOT MESSAGE
========================================================= */

function removeForgotMessage() {

    const existingMessage =
        document.querySelector(
            ".login-card > .login-error"
        );


    if (existingMessage) {

        existingMessage.remove();

    }

}


/* =========================================================
   10. ENTER KEY SUPPORT
========================================================= */

document.addEventListener(
    "keydown",
    function (event) {

        if (event.key !== "Enter") {
            return;
        }


        const activeElement =
            document.activeElement;


        if (
            activeElement &&
            (
                activeElement.id === "username" ||
                activeElement.id === "password"
            )
        ) {

            const form =
                document.getElementById(
                    "loginForm"
                );


            if (form) {

                /*
                 * Browser will naturally submit
                 * the form.
                 */

            }

        }

    }
);