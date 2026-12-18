document.addEventListener("DOMContentLoaded", function () {

    initializePasswordVisibility();
    initializePasswordForm();

});


/* =========================================================
   PASSWORD VISIBILITY
========================================================= */

function initializePasswordVisibility() {

    const buttons =
        document.querySelectorAll(".show-password");

    buttons.forEach(function (button) {

        button.addEventListener("click", function () {

            const targetId =
                button.getAttribute("data-target");

            const input =
                document.getElementById(targetId);

            if (!input) {
                return;
            }

            if (input.type === "password") {

                input.type = "text";

                button.textContent = "Hide";

            } else {

                input.type = "password";

                button.textContent = "Show";

            }

        });

    });

}


/* =========================================================
   FORM VALIDATION
========================================================= */

function initializePasswordForm() {

    const form =
        document.getElementById(
            "changePasswordForm"
        );

    const newPassword =
        document.getElementById(
            "new_password"
        );

    const confirmPassword =
        document.getElementById(
            "confirm_password"
        );

    const button =
        document.getElementById(
            "changePasswordButton"
        );


    if (!form) {
        return;
    }


    form.addEventListener(
        "submit",
        function (event) {

            const password =
                newPassword.value;

            const confirm =
                confirmPassword.value;


            /* Minimum length */

            if (password.length < 8) {

                event.preventDefault();

                alert(
                    "Password must contain at least 8 characters."
                );

                newPassword.focus();

                return;
            }


            /* Uppercase */

            if (!/[A-Z]/.test(password)) {

                event.preventDefault();

                alert(
                    "Password must contain at least one uppercase letter."
                );

                newPassword.focus();

                return;
            }


            /* Lowercase */

            if (!/[a-z]/.test(password)) {

                event.preventDefault();

                alert(
                    "Password must contain at least one lowercase letter."
                );

                newPassword.focus();

                return;
            }


            /* Number */

            if (!/[0-9]/.test(password)) {

                event.preventDefault();

                alert(
                    "Password must contain at least one number."
                );

                newPassword.focus();

                return;
            }


            /* Special character */

            if (!/[^A-Za-z0-9]/.test(password)) {

                event.preventDefault();

                alert(
                    "Password must contain at least one special character."
                );

                newPassword.focus();

                return;
            }


            /* Match */

            if (password !== confirm) {

                event.preventDefault();

                alert(
                    "New password and confirm password do not match."
                );

                confirmPassword.focus();

                return;
            }


            /* Loading */

            button.disabled = true;

            button.textContent =
                "Updating Password...";

        }
    );

}