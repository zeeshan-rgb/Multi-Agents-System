# Web app design

**Status: implemented for Phases 1 and 2.** The name "AI Workforce" is a placeholder until the product has one.

## Idea

Agents do the work and people stay in control. The interface is calm, and one colour marks the moments that need a person.

| Rule | Detail |
| --- | --- |
| Amber means a person needs to act | Used for unanswered invitations today and for approvals later. Never used for decoration. |
| Petrol frames, white works | The dark side holds navigation. Content sits on a light, plain ground. |
| One typeface | Schibsted Grotesk, served from our own site |
| Lists before cards | People, workspaces and activity are lists that can be scanned |
| Nothing pretends to work | The menu lists only working sections. The overview names what is not available yet. |

Colours are defined once in `apps/web/src/app/globals.css`.

## Screens

Sign in, create an account, recover a password, accept an invitation, create an organization, and inside an organization: overview, members, workspaces, AI (limits, keys, models, trial, usage), activity and settings.

## Language

- A button says what it does, and the result uses the same words: "Send invitation", then "Invitation sent".
- An error says what happened and what to do next. It never blames the person.
- Removing or deleting asks first, and says what will be lost.

## Behaviour

- Controls a person may not use are hidden. The API still checks every request.
- One-time links are removed from the address bar as soon as they are read.
- Every page works at 360 pixels wide, with a keyboard, and announces messages to screen readers.

## Not done yet

Dark mode, languages other than English, and a page to manage your own profile and sessions.
