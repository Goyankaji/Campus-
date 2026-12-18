/* STUDENT RESOURCES & BLOG JS */
document.addEventListener("DOMContentLoaded", function () {
    loadCommunityPosts();
    setupCreatePost();
});

function loadCommunityPosts(category) {
    var feed = document.getElementById("communityFeed");
    if (!feed) return;

    feed.innerHTML = '<div style="text-align: center; padding: 40px; color: var(--text-muted);"><i class="fa-solid fa-spinner fa-spin" style="font-size: 24px;"></i><br>Loading discussion &amp; resources...</div>';

    var url = "/api/student/community/posts";
    if (category && category !== "ALL") url += "?category=" + encodeURIComponent(category);

    fetch(url)
        .then(function (res) { return res.json(); })
        .then(function (res) {
            if (!res.success) return;
            var posts = res.data || [];

            if (posts.length === 0) {
                feed.innerHTML = '<div style="text-align: center; padding: 48px; background: var(--bg-surface); border: 1px solid var(--border-color); border-radius: var(--radius-lg); color: var(--text-muted);">No posts found in this category. Be the first to share your experience!</div>';
                return;
            }

            feed.innerHTML = posts.map(function (p) {
                var pinBadge = p.is_pinned ? '<span style="font-size: 11px; background: var(--primary-glow); color: var(--primary); padding: 2px 8px; border-radius: 4px; font-weight: 700; margin-left: 8px;"><i class="fa-solid fa-thumbtack"></i> Pinned</span>' : '';

                return '<div class="post-card" id="postCard_' + p.post_id + '">' +
                    '<div class="post-author-row">' +
                        '<div class="student-user-avatar" style="width: 36px; height: 36px; font-size: 13px;">' + (p.username[0] || 'U').toUpperCase() + '</div>' +
                        '<div>' +
                            '<div style="font-weight: 700; color: var(--text-main); font-size: 13.5px;">' + escapeHtml(p.username) + ' <span style="font-size: 11.5px; color: var(--text-dim); font-weight: normal;">(' + p.role_name + ')</span>' + pinBadge + '</div>' +
                            '<div style="font-size: 11.5px; color: var(--text-dim);">' + (p.created_at_formatted || '') + ' &bull; <span style="color: var(--primary); font-weight: 600;">' + p.category + '</span></div>' +
                        '</div>' +
                    '</div>' +
                    '<h3 style="font-size: 16px; font-weight: 700; color: var(--text-main); margin-bottom: 8px;">' + escapeHtml(p.title) + '</h3>' +
                    '<div style="font-size: 13.5px; color: var(--text-muted); line-height: 1.6; white-space: pre-line;">' + escapeHtml(p.content) + '</div>' +
                    '<div style="margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--border-color); display: flex; align-items: center; justify-content: space-between;">' +
                        '<button type="button" class="btn-student btn-student-outline" style="padding: 6px 12px; font-size: 12.5px;" onclick="toggleComments(\'' + p.post_id + '\')"><i class="fa-regular fa-comment"></i> ' + (p.comment_count || 0) + ' Comments</button>' +
                    '</div>' +
                    '<div class="comments-section" id="commentsSection_' + p.post_id + '" style="display: none; margin-top: 14px;">' +
                        '<div class="comments-list" id="commentsList_' + p.post_id + '"></div>' +
                        '<div style="display: flex; gap: 8px; margin-top: 10px;">' +
                            '<input type="text" class="form-control" id="commentInput_' + p.post_id + '" placeholder="Write a constructive response..." style="font-size: 13px;">' +
                            '<button type="button" class="btn-student btn-student-primary" onclick="submitComment(\'' + p.post_id + '\')" style="padding: 8px 16px; font-size: 13px;">Reply</button>' +
                        '</div>' +
                    '</div>' +
                '</div>';
            }).join("");
        });
}

function setupCreatePost() {
    var btn = document.getElementById("openNewPostModalBtn");
    var modal = document.getElementById("newPostModal");
    var form = document.getElementById("newPostForm");

    if (btn && modal) {
        btn.addEventListener("click", function () { modal.classList.add("show"); });
    }

    if (form) {
        form.addEventListener("submit", function (e) {
            e.preventDefault();
            var payload = {
                title: document.getElementById("postTitleInput").value.trim(),
                content: document.getElementById("postContentInput").value.trim(),
                category: document.getElementById("postCategorySelect").value
            };

            fetch("/api/student/community/post", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            })
            .then(function (res) { return res.json(); })
            .then(function (res) {
                if (res.success) {
                    window.showStudentToast(res.message, "success");
                    modal.classList.remove("show");
                    form.reset();
                    loadCommunityPosts();
                } else {
                    window.showStudentToast(res.message, "error");
                }
            });
        });
    }
}

window.toggleComments = function (postId) {
    var sec = document.getElementById("commentsSection_" + postId);
    if (!sec) return;

    if (sec.style.display === "none") {
        sec.style.display = "block";
        loadComments(postId);
    } else {
        sec.style.display = "none";
    }
};

function loadComments(postId) {
    var list = document.getElementById("commentsList_" + postId);
    if (!list) return;

    list.innerHTML = '<div style="font-size: 12px; color: var(--text-dim); padding: 8px;">Loading comments...</div>';

    fetch("/api/student/community/post/" + postId + "/comments")
        .then(function (res) { return res.json(); })
        .then(function (res) {
            if (res.success) {
                var comments = res.data || [];
                if (comments.length === 0) {
                    list.innerHTML = '<div style="font-size: 12px; color: var(--text-dim); padding: 8px;">No comments yet. Start the conversation!</div>';
                } else {
                    list.innerHTML = comments.map(function (c) {
                        return '<div class="comment-box">' +
                            '<div style="display: flex; justify-content: space-between; font-size: 12px;">' +
                                '<strong style="color: var(--text-main);">' + escapeHtml(c.username) + '</strong>' +
                                '<span style="color: var(--text-dim);">' + (c.created_at_formatted || '') + '</span>' +
                            '</div>' +
                            '<div style="font-size: 13px; color: var(--text-muted); margin-top: 4px;">' + escapeHtml(c.comment) + '</div>' +
                        '</div>';
                    }).join("");
                }
            }
        });
}

window.submitComment = function (postId) {
    var input = document.getElementById("commentInput_" + postId);
    if (!input || !input.value.trim()) return;

    fetch("/api/student/community/comment", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ post_id: postId, comment: input.value.trim() })
    })
    .then(function (res) { return res.json(); })
    .then(function (res) {
        if (res.success) {
            input.value = "";
            loadComments(postId);
        } else {
            window.showStudentToast(res.message, "error");
        }
    });
};
