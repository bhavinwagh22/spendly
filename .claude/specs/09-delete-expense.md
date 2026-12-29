# Spec: Delete Expense

## Overview
Step 9 lets a logged-in user delete any of their own expenses via
`POST /expenses/<id>/delete`. The delete action lives on the existing
edit-expense page (`/expenses/<id>/edit`): a small "Delete" form below the
edit form POSTs to the delete route, and on success the user is redirected
to `/profile` with a confirmation flash. Ownership is enforced exactly like
Step 8: a helper fetches the row scoped to the current user and the delete
query is double-guarded by `user_id` in its `WHERE` clause — any expense that
doesn't exist or belongs to someone else is a 404. One new query helper is
added to `database/db.py`: `delete_expense`. Deletion is POST-only — no
GET delete, so links or prefetchers can never destroy data.

## Depends on
- Step 1: Database setup (`expenses` table exists with all required columns)
- Step 3: Login / Logout (`session["user_id"]` is set and enforced)
- Step 8: Edit Expense (`templates/edit_expense.html` exists; the delete
  button lives there)

## Routes
- `POST /expenses/<int:id>/delete` — delete the expense and redirect to
  `/profile` — logged-in only. GET is NOT a valid method (Flask's default
  405 response is fine).

## Database changes
No new tables or columns. `delete_expense` is a parameterised `DELETE`
scoped to both `id` and `user_id`.

## Templates
- **Modify**: `templates/edit_expense.html`
  - Below the existing "Save Changes" button (still inside the `.auth-card`),
    add a **separate** `<form method="POST">` that posts to
    `url_for('delete_expense', id=expense_id)`:
    - A short warning line above the button ("Deleting removes this
      expense permanently.") using an existing or new CSS class — no
      inline styles, no JS.
    - A single submit button labelled "Delete expense" (class
      `btn-delete`), styled muted/danger-adjacent but built from the
      site's CSS variables.
  - The edit form's "Save Changes" and the delete button must live in
    **separate `<form>` elements** so submitting one never POSTs the
    other's action.

## Files to change
- `database/db.py`
  - Add `delete_expense(expense_id, user_id)` — issues a parameterised
    `DELETE FROM expenses WHERE id = ? AND user_id = ?`, commits, and
    returns the number of rows affected (0 when the expense doesn't exist
    or belongs to another user — no error raised). Same house style as
    `update_expense` (get_db(), try/finally close, parameterised).
- `app.py`
  - Import `delete_expense` from `database.db`.
  - Replace the placeholder GET route `@app.route("/expenses/<int:id>/delete")`
    with:
    ```python
    @app.route("/expenses/<int:id>/delete", methods=["POST"])
    def delete_expense_route(id):
    ```
    - No `session.get("user_id")` → `redirect(url_for("login"))`
    - `expense = get_expense_by_id(id, user_id)`; if `None` → `abort(404)`
    - Call `delete_expense(id, user_id)`; `flash("Expense deleted.",
      category="success")`; `redirect(url_for("profile"))` (PRG).
  - Keep the view function named `delete_expense` (that's what
    `url_for('delete_expense')` in the template resolves to) and import the
    DB helper aliased, e.g. `from database.db import delete_expense as
    remove_expense_row`, so the two names don't collide.
- `templates/edit_expense.html`
  - Add the delete form described above.

## Files to create
None.

## New dependencies
None.

## Rules for implementation
- No SQLAlchemy or ORMs — raw `sqlite3` only via `get_db()`
- Parameterised queries only — never string-format values into SQL
- Deletion is **POST-only**. A GET request to `/expenses/<id>/delete` must
  return 405 (Flask default) — never delete on a link visit.
- `get_expense_by_id` must be called before deleting (ownership gate, same
  as Step 8); unknown or foreign id → 404.
- `delete_expense` must include `user_id = ?` in its `WHERE` clause as a
  second ownership guard.
- Unauthenticated POSTs redirect to `/login`.
- After a successful delete, redirect to `url_for("profile")` — do NOT
  render the edit form again (the row is gone).
- Use CSS variables — never hardcode hex values
- No inline styles in templates
- Currency must always display as ₹ — never £ or $

## Tests to write
File: `tests/test_delete_expense.py`

### Unit tests
| Function | Input | Expected output |
|---|---|---|
| `delete_expense` | valid `expense_id`, correct `user_id` | returns 1; row gone from DB |
| `delete_expense` | valid `expense_id`, wrong `user_id` | returns 0; row unchanged, no error |
| `delete_expense` | non-existent `expense_id` | returns 0; no error |

### Route tests
`POST /expenses/<id>/delete` — unauthenticated:
- Redirects to `/login` (302)

`GET /expenses/<id>/delete` — authenticated:
- Returns 405 (method not allowed); the expense row still exists

`POST /expenses/<id>/delete` — authenticated, own expense:
- Redirects to `/profile` (302)
- Row is gone from the database (`get_expense_by_id` returns `None`)
- The expense no longer appears on `/profile`

`POST /expenses/<id>/delete` — authenticated, other user's expense:
- Returns 404
- The other user's row is unchanged

`POST /expenses/<id>/delete` — authenticated, non-existent id:
- Returns 404

`POST /expenses/<id>/delete` — authenticated, own expense, then GET
`/expenses/<id>/edit`:
- Returns 404 (deleted rows can no longer be re-edited)

Template check:
- `GET /expenses/<id>/edit` body contains the delete form's
  `action="/expenses/<id>/delete"` and `method="post"` in a form
  separate from the edit form (two `<form>` elements on the page).

## Definition of done
- [ ] Deleting via a link (GET) does NOT delete the expense (405)
- [ ] While logged out, `POST /expenses/<id>/delete` redirects to `/login`
- [ ] POST for a non-existent or other user's expense returns 404 and changes nothing
- [ ] The edit page shows a Delete button that POSTs to the correct URL in its own form
- [ ] Clicking Delete removes the row and lands on `/profile` with a "Expense deleted." flash
- [ ] The deleted expense no longer appears on the dashboard or its edit page
