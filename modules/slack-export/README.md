# slack-export

Write Slack workspaces as bilbo conversation files, one per chat and month, so `bilbo recall` finds what was said: channels, DMs and group DMs, with their thread replies. For a NixOS machine with a Chrome that stays signed in to each workspace. It needs no app and no token.

## Use

With [the dnix input available](../../README.md#use-a-module), add:

```nix
{ inputs, ... }: {
  imports = [ inputs.dnix.nixosModules.slackExport ];
  dnix.slackExport = {
    enable = true;
    start = "2027-01-31";
    timeZone = "Europe/Lisbon";
    readers = [ "alice" ];
    workspaces.acme = {
      url = "https://acme.enterprise.slack.com/";
      ignore = [ "C0NOISE1" ];
    };
  };
}
```

[The option definitions](default.nix) also have `chrome`, the debugger's address, `http://127.0.0.1:9222` by default, and `calendar`, 12:00 and 19:00 every day by default. A workspace's name takes `a` to `z`, digits and `_`, and the names of its chats end with it, as in `#general (acme)`. Renaming a workspace in the settings makes a new folder whose files carry the ids of the old one, so bilbo refuses them while it holds the old files.

Each workspace has its own `slack-export-<name>` service and timer, run by the system user `slack-export`, which the module makes. Its files are in `/var/lib/slack-export/<name>` (`directory`), which the `readers` read. A user who was logged in before the switch gets the group at the next login, and a running user manager only when it restarts. Where Chrome is a unit of yours, order the services after it.

Then, as a reader, make bilbo follow each folder:

```sh
bilbo remember /var/lib/slack-export/acme --kind conversation --follow
```

## What a run does

A run opens a tab of its own on `https://app.slack.com/robots.txt`, a page that runs no script, so Slack's web client does not start and nothing is marked read or shown as read. It calls only read methods from inside that page, with the session the browser holds there, and closes the tab. The token never leaves the page.

The calls go one at a time with 1.5 seconds between them, to stay under the rate Slack documents, and the timers have no random delay. Neither hides anything: Slack sees these calls as made by your session.

- A **full** run happens when the last one is over 20 hours old, so once a day. It reads 90 days of the history of every chat, and the replies of every thread with a reply in the last 14 days.
- Any other run is **light**. It reads the chats that Slack says have something new since the last good run, and those it gives no time for, as most group DMs, from one day before that run. A reply or an edit in a thread that began before that mostly waits for the next full run, so there the copy can be about a day old.
- Two searches, for messages to you and from you, find chats that neither of Slack's two lists shows.
- After a gap in the runs both windows grow to cover it.

A message gets a line once it is 20 minutes old. A reply goes into the file of the month of its thread's first message. Messages sent before `start` are read, to find threads, and not written.

A later edit changes its line, which keeps its time and author. A line is marked deleted only when a second call for that message does not find it either, only for messages of the last 14 days, and at most 20 in a run. An empty history for three or more lines the files hold in the window fails the chat, as does an empty thread whose first message, or a reply of it, the history still shows. One or two held lines that Slack wrongly answers as empty, on the read and again on the second call, are still marked deleted. A file is replaced whole through a rename, and a chat is written only after all of it was read.

## What goes in

Text, with mentions and links as words, the text of a bot's or a shared message's attachments, and file names. An app that posts under a name of its own is written as `name (app)`. The content of files, reactions and system messages, such as joins and new topics, stay out. Text and file names pass the filter that [the WhatsApp export](../whatsapp-export/README.md#secrets) describes, with the same misses. A filter rule added later does not reach lines already written once their messages are out of the window.

## Chats left out

`ignore` takes ids, which stay when a name changes. An id is at the bottom of a channel's details in Slack and in its link after `/archives/`. DMs and group DMs can be ignored too, and a channel you join later is exported.

No call names an ignored chat, though its name still reaches the script, because Slack lists every chat in one answer. A channel shared between two workspaces has to be on the list of each. A message shared from an ignored channel into another chat belongs to that chat. The two searches also return text of ignored chats, which is dropped unread, and a mention of an ignored channel reads `#channel`. A run counts the ids that matched no chat and goes on, so check that count after you change the list: a typing mistake leaves the channel in.

Files of a chat that goes on the list stay as they are and are not read again. To take the chat out of bilbo, switch first, then run `bilbo forget` on the entry of each month, then delete the files.

## What is missed

- An edit of a message sent over 90 days ago, and a deletion of one sent over 14 days ago.
- A reply in a thread whose first message is over 90 days old, unless it was also sent to the channel.
- An edit of a reply in a thread that has had no new reply for 14 days. A new reply before `start` in such a thread does not count.
- A chat that neither list shows, whose messages the search for the last 30 days does not return.
- In a chat first read after `start`, such as a channel you joined later, the replies of a thread that began before `start` and has had none for 14 days.
- A message posted and deleted between two runs, and what was said in a chat you left before the run.
- A bot's message that says everything in blocks, with no text and no attachment.
- A deleted reply stays when its thread began over 90 days ago.

A public channel you left still answers, so one that has files stays in the full run: add it to `ignore`. Joining a channel brings in what it holds since `start`, at most 90 days back. A workspace that deletes old messages by policy looks like a person who deletes them.

## Freshness and recovery

A run that read every chat and wrote every file touches `.last-good-run` in the workspace's folder. Otherwise it fails and leaves the marker, so alert on its age: with the default `calendar` the runs are 7 and 17 hours apart. The module sends no alert itself.

The journal of a run holds one line of counts, or the error's type, the script's line and Slack's code, such as `invalid_auth`. It holds the id of a chat that failed, and no text, name or other id.

- **Signed out.** Sign in again in that Chrome. The next run reaches back to the last good one. `no_session` can also mean that the network was down.
- **A broken file** is left alone and its chat is skipped. Delete it, and the next full run writes the 90 days it still reads.
- **A chat that fails with `empty_answer`.** Where three or more messages of a chat were all deleted and nothing newer is in it, the run cannot tell that from a wrong answer. It fails until a new message arrives there. Do not wait for the lines to age out: a failing chat holds the marker back, and the window keeps reaching a day before it. To end it, delete that chat's files, or add it to `ignore`.
- **Two runs at once.** One run holds a folder. A second one, such as a run by hand beside the timer, fails with `another_run` before it calls Slack.
- **Another account.** The files carry the workspace's id, and a run that sees another one stops. Another person signed in to the same workspace is not noticed.
- **The marker or the folder is lost.** The next run reads from `start`, with the same ids. What was deleted in Slack does not come back.

## Checks

`nix build .#checks.aarch64-darwin.slack-export` runs the exporter's tests against a fake tab, the module's options, and the built command against a fake of Chrome's debugger.
