# How an Agent Build Scenario Is Built

Dec 21, 2026 · Ferréol de Naurois

The method used for the seven scenarios of the Trading Application, written so it can be applied to another application or project. A scenario gives developers a piece of work that people do by hand today, in an environment where agents can do it through a service, with the expected result known in advance.

## Principles

- The application is used as it is wherever possible; a scenario adds the records and actions the work needs, and nothing else
- The scenario describes the work and the expected outcome, not the agents: how they are built and split is for the development team
- The agents read and act through the same service as the screens; every action on a screen has a service call
- Analysis is recorded directly; anything that changes a record, sends a message or commits the firm is proposed and decided by another person
- A record is only amended to what is already on file somewhere else in the application
- Every party, person, identifier, file and figure is fictional and marked as such; rates and limits are marked illustrative

## The Steps

### 1. Start From the Use Case Page

Take the process map of the use case and mark each step as run by rule, done by an agent, or kept by a person. The agent steps define what the scenario has to make possible; the human steps define the approvals.

| From the page | Becomes in the scenario |
|---|---|
| Agent steps | The work to support: what is read, what is concluded, what is proposed |
| Human steps | Who decides each proposal |
| Automation steps | What the application does by rule, before and after the decision |
| Systems and records named | The records the agents must be able to read |

### 2. Review What the Application Already Has

Read the code and the data before proposing anything. List what exists, what is missing and what a new issue could break.

- Screens and service calls that already cover part of the work
- Records the cause would be read from: present, partial or missing
- Data that could carry the issues without new records
- Other scenarios and screens that share the same data

### 3. Design the Issues

| Rule | Reason |
|---|---|
| One cause per issue, each cause different | Each issue tests one piece of reasoning |
| The cause is visible only by reading two records together | A single field lookup is not agent work |
| At least one issue where the obvious rule gives the wrong answer | Shows the value of the analysis, for example ranking by cost and not by value |
| At least one issue that ends with a person deciding | Shows where the agent stops |
| One file that concerns no issue | Tests that the agents leave it alone |
| Uneven sizes, dates and counterparties | A regular pattern reads as made up |
| An expected outcome for every issue, written before building | It becomes the answer key |

### 4. Agree the Open Decisions

Put the choices that change the build to the owner as a short list: how many issues, which records to add, how impact is measured, what leaves the application and who approves it. Build after the answers.

### 5. Plant the Issues in the Day

- The issues are part of the day: they replay the same way after every reset, and one switch starts a day without them
- Seeding runs once per working copy and can be called again safely
- New rows are copied from existing rows of the same kind and then changed, so every column stays valid
- A planted trade gets the messages that the rest of the application expects of it (capture, report, confirmation), or other screens raise exceptions on it
- Taking the clock back removes what was done after that time

### 6. Add the Records and the Files

- Each record the cause is read from gets its own read-only service call
- Evidence from outside arrives as files in a drop folder of its own, received at the time of the clock
- A file that names an open case is linked to it by rule; any other file is linked by hand
- Sample files carry the names, references and amounts of the planted data, a sender, a date and a "not a real document" line

### 7. Add the Work

| Kind of step | How it is recorded |
|---|---|
| Assessment: cause, priority | Directly, with the name of who recorded it |
| Action | A proposal with a reason, checked against the records when proposed and again when decided |
| Decision | By another person in the team that owns the action |
| Effect | What the approval sends or posts, listed back in the answer |

Refusals are part of the design: an action that the records do not support is rejected with a sentence that says why.

### 8. Write the Answer Key

One service call returns, for each issue, the cause, the expected action, the expected outcome and whether it is closed. It is for testing and is not an input to the agents.

### 9. Test

| Test | What it proves |
|---|---|
| Every read call compared before and after the change, at the same clock time | The new issues changed only what was intended |
| Answer keys of the other scenarios | Earlier scenarios are intact |
| The full scenario through the service, with every refusal | The work can be done without the screens |
| Clock taken back after the work | The day returns to its starting state |
| Service log | No error raised by the new code |

### 10. Walk the Work by Hand

Do the scenario on the screens as a person would, at the times of the day it happens, and take a screenshot at each step. The walk is the reference for the developers and the demo script until the agents exist.

### 11. Write the Scenario Document

| Section | Content |
|---|---|
| The Situation | The business context, the rules, who decides what |
| The issues | What is planted, with the expected outcome of each |
| The Work as a Person Does It Today | The walk, one step per screenshot |
| Proposed To-Do List for the Agents | Tasks by job, assuming several specialized agents |
| Report (to be confirmed), Working Together (to be confirmed) | Left open for the development team |
| Where to Look | Screen and service call for each thing to read |
| How to Act | Screen and service call for each action, and what an approval sends |
| Done When | The checks that the scenario is complete |

## Checklist

- Issues replay after a reset and can be switched off
- Each record has a read call; each action has a write call
- No action without a second person; no amendment beyond what is on file
- Answer key shows every issue closed after the walk
- Other scenarios unchanged
- Sample files, drop folder and their README in place
- Scenario document, index pages and technical reference updated
