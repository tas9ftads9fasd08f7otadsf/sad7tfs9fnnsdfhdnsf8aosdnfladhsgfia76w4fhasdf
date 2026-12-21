---
name: claude-google-signin
description: "Signing a Claude Code session on this Mac into a Claude account through Google, in a named Safari profile: the Terminal steps, the sign-in pages, the trust and remote prompts, and the traps (old account, Touch ID autofill, usage limit)"
---
<!-- Generated from nakedearth-maps/configs: edit there. -->

# Signing Claude Code in with Google

Sign a session on this Mac into a Claude account that signs in with Google, using a Safari profile
for that account so the right Google account is picked. The steps were run on 2026-12-19 with
Claude Code v2.1.353 and macOS; menu names and prompts can change.

## Never put secrets in chat or in the repo

- The Google password is typed by hand or autofilled by the password manager. Never paste it into
  a chat, a PR, a commit or a file. If it was pasted, tell the owner to rotate it.
- The account email is private. Use `<account-email>` in anything committed. The board and the
  local `CLAUDE.md` may hold it (mac-board skill).
- Temporary files and screenshots go in the tree's `.build`, not a Claude scratchpad.

## 1. Safari profile

1. Use the profile that holds the account (for example `Slovensko SK`), or create one in Safari's
   profile menu.
2. Open a window in that profile through the menu, not by clicking: System Events clicks
   `File > New Window > <profile name>`. Terminal must be allowed to control Safari
   (System Settings > Privacy & Security > Automation). The first attempt times out until the
   prompt is answered.
3. Check with a screenshot that the window's profile name is the one wanted.

## 2. Start Claude Code in its config folder

- The alias for a config folder is `CLAUDE_CONFIG_DIR=$HOME/.claude-<name> command claude`. The
  board's account folders are listed in `shared/CLAUDE.md` of the local tree; the alias is in
  `~/.zshrc` (for example `claude3`).
- Run it with `--dangerously-skip-permissions` only when the owner asks for it: it runs tools
  without asking.

## 3. Trust and log out

- The first run in a folder asks "Trust this folder?". Choose "Yes, I trust this folder" only
  when the owner has said so. In the home folder it lasts only for the session, so it asks again
  in each new session.
- If an old account is signed in, run `/logout` first. It answers "Successfully logged out".

## 4. Log in

1. Choose "Claude account with subscription" as the login method. It opens claude.ai in the
   default browser; if that is not the Safari profile wanted, copy the URL into a window of that
   profile.
2. Click "Continue with Google". The Google chooser lists the accounts in that profile: pick the
   account.
3. On the password page, enter the password from the password manager. If macOS's Touch ID or
   password AutoFill sheet appears, choose Cancel on it, then type into the field.
4. The "You're signing back in to Claude" page: Continue.
5. The Claude Code authorization page shows "Signed in as <account-email>": Authorize.
6. The page "Build something great — You're all set up for Claude Code" means the token is
   saved. Return to Terminal, which shows "Logged in as <account-email>. Press Enter to continue".

Check the Terminal line says the account the owner named, before going on.

## 5. First-run prompts in Terminal

- macOS may ask whether Terminal may control Terminal (keystrokes to the prompt). Allow it, or
  the session cannot be driven by keystroke.
- Press Enter through the security notes.
- "Use Claude Code's terminal setup?" changes Terminal's own settings (bell, keys): decline with
  Escape unless the owner asks for it.
- Trust the folder as in step 3.
- The prompt is then ready. Check it with a screenshot.

## 6. Remote control

- The command is `/remote-control`. `/remote-connection` is unknown in this version: type
  `/remote` to see the matches. It prints "is active" and a claude.ai/code link to continue the
  session elsewhere.

## 7. Worker instructions

- Send instructions to the prompt only after the owner has approved their text, because a
  skip-permissions session acts on them at once.
- A usage limit can stop a session at once ("You've hit your 5-hour limit, resets at …"). A
  message sent then may be dropped: check the session after the reset and send it again.

## Notes

- Driving Terminal from a script uses System Events: `keystroke` for text, `key code 36` for
  Enter, `key code 125` for Down, `key code 53` for Escape. Activate Terminal first each time.
- A screenshot (`screencapture -x -t jpg <file>`) is the check after every step.
