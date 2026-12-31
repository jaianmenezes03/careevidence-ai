# Screen reader script (NVDA on Windows)

**Status: not tested. Pending Jaian.** No agent can do this pass, and axe does not replace it. Until the table at the end is filled in by a person, every document says "screen reader: not tested".

It takes about 20 minutes. The data is synthetic.

## Before you start
- In `frontend/`, run `npm run dev:fixture` and open `http://127.0.0.1:5173/cases` in Chrome or Firefox, at 100% zoom
- Start NVDA with its default settings. The NVDA key is Insert. Turn on the Speech Viewer (NVDA menu, Tools), so you can copy what it said
- Do not use the mouse. Do not look at the screen when a step asks what you understood

## Steps
For each step, write "yes", "no" or "in part", and copy what NVDA said when the answer is not "yes".

1. **Skip the header.** Load the page and press Tab once, then Enter. *Expected:* "Skip to content, link", and then the reading goes on from the main area
2. **Know where you are.** Press H a few times, then NVDA+T. *Expected:* each heading with its level, and the name of the screen in the title of the window
3. **Open a case.** Go to the link `case_syn_fixture_01` and press Enter. *Expected:* the details of the case are announced or reached with one key, and you can tell its status without seeing the color
4. **Read a requirement.** Open `/cases/case_syn_fixture_01/evidence?run=run_syn_fixture_review`. Go to `service-date` with B and press Enter. *Expected:* "service-date Contradictory, button, collapsed", and then "expanded"
5. **Follow a citation.** In the open requirement, go to "Show in document" and press Enter. *Expected:* you learn that a document opened, its page, and the cited text, without seeing the yellow mark
6. **Understand a blocked action.** Go to "Mark draft as reviewed". *Expected:* it is announced as unavailable, with the reason: one document is missing and two sources disagree. Pressing Enter does nothing
7. **Use a dialog.** Go to "Request correction" and press Enter. Move with Tab to the end and back, then press Escape. *Expected:* the title of the dialog is read, the focus does not leave it, and it returns to the button
8. **Read the graph.** Open `/knowledge/evidence/case_syn_fixture_01?run=run_syn_fixture_review&view=graph`. Go through the boxes with Tab, open one with Enter, then change to the tab "Table". *Expected:* each box says its kind and its name, and the table gives the same relations. Say which of the two you would use
9. **Read the timeline.** Open `/ai-lab/runs/run_syn_fixture_review`. Go to the list of tasks, choose `retrieval`, then open "Times of each attempt". *Expected:* you can say how long the task took and how many attempts it had, without the bars
10. **Hear a change.** Open `/ai-lab/runs/run_syn_fixture_case_03` and cancel the run with the keyboard. *Expected:* "Cancel requested" is announced, then "Cancelled" after some seconds, once each, and nothing else interrupts

## Result

| Date | Who | NVDA version | Browser and version | Commit |
|---|---|---|---|---|
| | | | | |

| Step | Answer | What NVDA said, when it was not "yes" |
|---|---|---|
| 1 | | |
| 2 | | |
| 3 | | |
| 4 | | |
| 5 | | |
| 6 | | |
| 7 | | |
| 8 | | |
| 9 | | |
| 10 | | |

A "no" becomes a fix with a test. An "in part" is discussed first.
