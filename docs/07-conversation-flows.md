# 07 - Conversation Flows

## State machine
Each pending piece of work is a `pending_action` with these states (same names as the DB enum in 08):

```
DRAFTING -> AWAITING_APPROVAL -> EXECUTING -> DONE
                |  \                  \-> FAILED
                |   \-> DRAFTING (Edit)
                \-> CANCELLED
```

- **DRAFTING:** the agent is composing or revising. No outward effects.
- **AWAITING_APPROVAL:** preview sent with buttons. Waits for the user.
- **EXECUTING:** the executor is running (idempotent; guarded by status transition in one DB transaction).
- **DONE / CANCELLED / FAILED:** terminal.

Only one open action per user per kind is allowed; a new request asks whether to replace the open one.

## Buttons
`Approve`, `Edit`, `Cancel`. Button ids: `approve:<action_id>`, `edit:<action_id>`, `cancel:<action_id>`. A typed "yes", "go", or "post it" is treated as Approve only when exactly one action is awaiting approval; otherwise the agent asks which one. Pressing a button on a stale action replies that it is no longer active.

Approval of `site_pr` requires role `admin`.

Implemented behavior (M3):
- Typed approvals: `yes`, `y`, `approve`, `go`, `post it`, `send it`, `looks good`, `do it` approve only when exactly one action is awaiting approval; with several the bot asks you to tap the button; with none the text goes to the model.
- `status` and `cancel all` are answered without calling the model.
- Tapping **Edit** moves the draft back to DRAFTING and asks what to change; the next message goes to the model, which revises the same draft.
- Only the owner (or an admin) can tap a draft's buttons. A tap on anything not currently awaiting approval, including after the 24 h expiry, gets "That draft is no longer active".
- Messages from one user are processed one at a time.

## Example: social post with video
```
Sam: new video for the spring camp, post it. "Registration opens Monday!"
Bot: Here's the draft:
     "Spring camp is almost here! Registration opens Monday. Save your spot. #SWSA"
     Channels: Instagram (Reel), Facebook, TikTok
     [Approve] [Edit] [Cancel]
Sam: [Edit] make it shorter
Bot: "Spring camp registration opens Monday! #SWSA"  [Approve] [Edit] [Cancel]
Sam: [Approve]
Bot: Posted to Instagram, Facebook, TikTok.
```

## Example: social post without video
```
Sam: post our holiday hours
Bot: Do you have an image to attach? Instagram needs one.
Sam: (sends image)
Bot: Draft ... Channels: Instagram, Facebook   [Approve] [Edit] [Cancel]
```

## Example: website update
```
Sam (editor): change the office phone number on the contact page to 555-0100
Bot: Website change: Update phone number

     contact.html (+1 -1)
     - <p>Phone: 555-0000</p>
     + <p>Phone: 555-0100</p>
     Push this to the staging site for review?  [Approve] [Edit] [Cancel]
Sam: [Approve]
Bot: Pushed to staging: https://staging.example.com/contact.html
     The staging site can take a minute to update.
     When it looks right, say "publish" and an admin can open the pull request to main.
Sam: publish
Bot: Only an admin can open the pull request to main. Please ask an admin to message me to publish it.
Admin: publish
Bot: Open a pull request from staging to main with these changes:
     - Update phone number
     Open the pull request to main?  [Approve] [Edit] [Cancel]   (admin only)
Admin: [Approve]
Bot: Opened the pull request from staging to main: <url>
     A person still needs to review and merge it on GitHub.
```
Banner: "Saturday's jumping is cancelled, too warm" -> `set_banner` -> a diff per page -> Approve -> staging. "Take the banner down" -> `clear_banner`. A typed "yes" approves a lone waiting site change just like a post; "publish" is not an approval, it goes to the model.

## Intent handling
The agent decides intent from the message: social post, website change, status question ("what's pending?"), or chat/help. Unclear requests get one clarifying question. Commands `status` and `cancel all` are handled before the model.

## Timeouts
Pending actions awaiting approval expire after 24 hours (matches the WhatsApp window) and move to CANCELLED.
