### instructions



This is the todo list.  it holds items that i would like to get done.  assess if any of them are major - would require significant time or endanger current functionality.  label them as such and defer - ask if I want to work on them.  even for routine items, if there are design features that seem vague, ask for details and flesh out the details by default before you implement changes.  i may just jot something down and want to make it more complete.




for other items, complete them and then move them in the file to the completed section with the timestamp and the commit identifier (if it is possible to get the identifier before committing.. if not, the timesetamp will do).  never commit to main.  remain on the same branch if NOT main, but checkout a new branch if on main.



put specific change notes below the item that was touched so i know how it was handled.











### prospective items



### major - needs planning mode







### completed



start server on open #completed 6/17/2026 commit#



collapse the credentials down #completed 6/17/2026



make sign in/out much smaller #completed 6/17/2026



add persistent logs... pick a size.  if there is a module just use that #completed 6/17/2026 (512 KiB rotating log at logs/gcal_auth.log)



move the list to the the left side of the rings #completed 6/17/2026



for upcoming items, add the time/days until it starts (sliding scale) #completed 6/18/2026

  - `formatUntilStart` wired in upcoming list when a ring is active; scale uses the active ring (minutes → hours → days → months).



so we don't need the items that are not highlighted to be blocked #completed 6/18/2026

  - All upcoming rows are clickable; dimmed rows stay visual-only. Click center clock or outside rings to clear active ring; Escape also clears. Time-travel "back to now" unchanged.



when clicking on an upcoming event, populate add/edit #completed 6/18/2026

  - Upcoming click sets `selectedEvent`, opens Add/Edit tab via `openForm(ev)`, highlights on ring.



screen slightly too tall / instructions hidden #completed 6/18/2026

  - Hint bar `display: none`; slightly tighter padding and dock height so layout fits `100vh` without scroll.



move or edit dates / google credentials #completed 6/18/2026

  - Calendar writes use local `dateTime` + `timeZone` (fixes UTC drift). All-day events get clear errors on drag/nudge. `restoreSession` checks `/api/status`. Walkthrough: `docs/gcal_credentials_fix.md`.

for all day events, dot at start of day #completed 6/18/2026

  - All-day events skip duration arc and end marker; small dot at day start (top of Day ring). Prep markers skipped.

bigger ring + zoom control #completed 6/18/2026

  - Default zoom 1.14× via `layoutRingSize()`; `−` / `+` under rings (persists `timeline_ring_zoom` in localStorage). Wider `ring-stage` (820px max).

event popup to right of ring #completed 6/18/2026

  - Removed top dock slot; tall narrow panel (132px) beside canvas in `ring-stage`, stacks action buttons vertically; hidden until an event is selected.
