# Morning brief for the Mac's Claude account (optional)

Shown on the Control Center's Claude page while the Mac is in focus. To set it up, open the
Claude desktop app on the Mac → Scheduled → New task, name it "Control Center morning
brief", schedule it daily at 07:00, and paste everything below the line as the
prompt. Leave out the Email part if work mail shouldn't appear on a screen at home.

---

Write today's morning brief for the user's Control Center wall dashboard and save it to the dashboard. It is read at a glance on a 1024x768 screen, so keep it short and concrete.

## 1. Gather (read-only)
Skip any source that is unavailable or fails and continue with the rest; never abandon the whole brief because one source failed. Never send, reply, archive, label, delete, accept, or edit anything anywhere.

a. **Calendar**: today's events from the user's calendar (use the calendar connector), plus anything tomorrow before 09:00. Note anything that needs preparation.
b. **Email**: threads from roughly the last 48 hours that need a reply, decision or action from the user (use the mail connector). Ignore newsletters, receipts, notifications and promotions.
c. **Dashboard context**: run this command and read its JSON output:
   ~/.control-center-agent/venv/bin/python ~/.control-center-agent/post_brief.py --context
   It lists this Mac's Claude Code sessions (state "waiting" = needs the user's input, "done" = finished and waiting for the user's reply, "working").
d. **Projects**: open tasks on the user's project or ticket boards if a connector for them is available. Focus on tasks due today, overdue, or in progress. Keep it to the most relevant few.

## 2. Compose the brief as JSON
{
  "date": "YYYY-MM-DD (today, local time)",
  "headline": "one sentence, max 140 characters, summarising the day and the most important thing to do",
  "sections": [
    {"title": "Calendar", "icon": "calendar", "items": [{"text": "09:00 Stand-up", "urgent": false}]},
    {"title": "Emails",   "icon": "mail",     "items": [...]},
    {"title": "Claude",   "icon": "claude",   "items": [...]},
    {"title": "Tasks",    "icon": "tasks",    "items": [...]}
  ]
}
Rules: keep this section order and omit empty sections. At most 5 items per section, each item plain text of at most 120 characters. Set "urgent": true only for things that need the user's action today. For emails name the sender and the topic only. Never include email addresses, phone numbers, links, codes, customer names or passwords. Write in English.

## 3. Save it
Pipe the JSON into the helper script on stdin, using a quoted heredoc so nothing in the text is expanded:
~/.control-center-agent/venv/bin/python ~/.control-center-agent/post_brief.py <<'EOF'
{ ...the JSON... }
EOF
It must print {"ok": true, ...}. If the dashboard can't be reached, say so in your final message.

Finish with a two-line summary of what the brief contains. Do not modify any files or settings.
