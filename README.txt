FIXED VERSION

Reason for the previous error:
The three templates incorrectly extended admin/base.html, but this project does not contain templates/admin/base.html.

This version follows the existing NOC Management page structure exactly:
- includes admin/components/sidebar.html
- includes admin/components/topbar.html
- loads the existing sidebar.css and topbar.css
- loads each page's own CSS/JS
- does NOT change the sidebar or topbar

Replace only these 9 files:
templates/admin/off_campus.html
static/css/admin/off_campus.css
static/js/admin/off_campus.js

templates/admin/pre_placed.html
static/css/admin/pre_placed.css
static/js/admin/pre_placed.js

templates/admin/startup_students.html
static/css/admin/startup_students.css
static/js/admin/startup_students.js
