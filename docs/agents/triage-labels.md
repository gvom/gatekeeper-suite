# Triage Labels

The skills speak in terms of five canonical triage roles. This file maps those roles to the strings used in this repo's tickets.

| Label in mattpocock/skills | Label in our tracker | Meaning                                       |
| -------------------------- | -------------------- | --------------------------------------------- |
| `needs-triage`             | `needs-triage`       | Maintainer needs to evaluate this ticket      |
| `needs-info`               | `needs-info`         | Waiting on reporter for more information      |
| `ready-for-agent`          | `ready-for-agent`    | Fully specified, ready to run unattended      |
| `ready-for-human`          | `ready-for-human`    | Requires human implementation                 |
| `wontfix`                  | `wontfix`            | Will not be actioned                          |

When a skill mentions a role (e.g. "apply the AFK-ready triage label"), write the corresponding string in the ticket's `**Triagem:**` line, replacing the previous one. A ticket holds one role at a time. These are not GitHub labels.

Edit the "Label in our tracker" column to match whatever vocabulary you actually use.
