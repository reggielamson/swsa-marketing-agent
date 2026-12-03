# 16 - Getting the Buffer and GitHub credentials

Covers M0 steps 6 and 7. Save every secret in LastPass first, then `.env`. Track completion in [PROGRESS.md](../PROGRESS.md).

---

## Part A - Buffer

### A1. Check your plan
Buffer limits how many API keys you can create: Free 1, Essentials 3, Team 5. Free also has the lowest request limits. You need three connected channels (Instagram, Facebook, TikTok); check that your plan allows that many channels.

### A2. Connect the channels
In Buffer, connect:
- **Instagram:** must be a Business or Creator account linked to a Facebook Page.
- **Facebook:** the Page.
- **TikTok:** the business TikTok account.

### A3. Create the API key
1. Sign in at publish.buffer.com.
2. Open **Settings -> API** (https://publish.buffer.com/settings/api).
3. Create a new API key and copy it. Buffer's docs don't say whether it is shown again, so save it to LastPass immediately.
4. Put it in `.env` as `BUFFER_API_KEY`.

### A4. Find the channel ids
The API is GraphQL at `https://api.buffer.com`, authenticated with `Authorization: Bearer <key>`.

First, get your organization id:
   ```graphql
   query GetOrganizations { account { organizations { id name } } }
```
Then list the channels (replace the org id):
```graphql
query GetChannels { channels(input: { organizationId: "YOUR_ORG_ID" }) { id name service } }
```
`service` tells you which is which (`instagram`, `facebook`, `tiktok`). Put the ids in `.env`:
```
BUFFER_CHANNEL_INSTAGRAM=
BUFFER_CHANNEL_FACEBOOK=
BUFFER_CHANNEL_TIKTOK=
```
Also note the organization id; the agent needs it for media uploads. Add `BUFFER_ORGANIZATION_ID` to `.env` (not yet in `.env.example`).

Channel ids are identifiers, not secrets. Run the queries from your own terminal with the key read from `.env`; don't paste the key into chat.

---

## Part B - GitHub

### B1. Create the `staging` branch
From a clone of the website repo:
```bash
git checkout main && git pull
git checkout -b staging
git push -u origin staging
```
Then in Plesk, make sure the staging site deploys from `staging` (step 8).

### B2. Protect `main`
GitHub repo -> **Settings -> Rules -> Rulesets -> New branch ruleset**:
- Target branch: `main`.
- Enable **Require a pull request before merging**.
- Enable **Block force pushes**.
- Leave the bypass list **empty**. If the token's owner is a repo admin and can bypass, the protection does nothing, because the agent's token could push straight to `main`.

### B3. Create the token
1. GitHub -> profile menu -> **Settings -> Developer settings -> Personal access tokens -> Fine-grained tokens -> Generate new token**.
2. Name: `swsa-marketing-agent`.
3. **Resource owner:** the account or organization that owns the website repo. (An organization may require an admin to approve the token.)
4. **Expiration:** pick a date (up to a year) and add a calendar reminder to rotate it. Write the date in PROGRESS.md.
5. **Repository access:** **Only select repositories**, and choose just the website repo.
6. **Permissions -> Repository permissions:**
   - **Contents:** Read and write
   - **Pull requests:** Read and write
   - (Metadata: Read is added automatically.) Nothing else.
7. Generate, copy, save to LastPass, and put it in `.env`:
   ```
   GITHUB_REPO=owner/repo
   GITHUB_TOKEN=
   ```

### B4. Optional but recommended: a bot account
A separate GitHub account (for example `swsa-agent-bot`) added to the repo with **Write** access (not Admin) keeps commits and PRs clearly separate from people, and it can't change branch protection. Create the token from that account if it can be given access to the repo; check that the fine-grained token's resource owner includes the repo. If it can't, use your own account's token with the empty bypass list above.

### B5. Check it
From your terminal, with the token loaded from `.env` (don't paste it into chat):
```bash
set -a; source .env; set +a
curl -sS -H "Authorization: Bearer ${GITHUB_TOKEN}" https://api.github.com/repos/${GITHUB_REPO}/branches/staging | head -20
```
A JSON object with `"name": "staging"` means the token can see the repo. A `404` or `403` means the repo selection or permissions are wrong.

---

## When done
Mark these in PROGRESS.md: `BUFFER_API_KEY`, `BUFFER_CHANNEL_INSTAGRAM`, `BUFFER_CHANNEL_FACEBOOK`, `BUFFER_CHANNEL_TIKTOK`, `GITHUB_REPO`, `GITHUB_TOKEN`, and steps 6 and 7.
