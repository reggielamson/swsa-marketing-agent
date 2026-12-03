# 00 - Overview

## Goal
Let a small set of approved people ask for social posts and website updates by WhatsApp message, and have an AI agent do the work with a human approval step before anything goes live.

## In scope
- WhatsApp conversation with allowlisted phone numbers.
- Social post drafting with Claude, publishing through Buffer (Instagram, Facebook, TikTok).
- Website edits in a GitHub repo: push to `staging`, then PR to `main`.
- Always-confirm: preview, then Approve / Edit / Cancel.

## Non-goals
- Public chatbot or customer support. Unknown senders are ignored.
- Merging PRs or deploying. A human merges on GitHub; Plesk handles deployment.
- Analytics, comment moderation, DMs on social platforms.
- Multi-tenant use. One business, one Buffer account, one repo.

## Roles
| Role | Social posts | Website edits to `staging` | Open PR to `main` |
|---|---|---|---|
| `admin` | yes | yes | yes |
| `editor` | yes | yes | no |

Roles are set per phone number in `config/users.yaml`.

## Glossary
- **Pending action:** a proposed outward-facing action (post, commit, PR) waiting for approval.
- **Executor:** the code that runs an approved pending action. The model cannot trigger it.
- **Channel:** a Buffer-connected social profile (Instagram, Facebook, TikTok).
- **Staging:** the `staging` git branch, deployed by Plesk to a review site.
- **24-hour window:** WhatsApp's period after a user's last message during which free-form replies are allowed.
