# whatsapp-export

Write [wacli](https://github.com/openclaw/wacli)'s WhatsApp archive as [bilbo conversation files](https://github.com/delucca/bilbo/wiki/Conversation-files), one per chat and month, so `bilbo recall` finds what was said. For a NixOS machine where `wacli sync` runs all the time and keeps a store. `wacli sync --once` is not enough, because it writes no `HEARTBEAT` and every run of the export then fails.

## Use

With [the dnix input available](../../README.md#use-a-module), add:

```nix
{ inputs, pkgs, ... }: {
  imports = [ inputs.dnix.nixosModules.whatsappExport ];
  dnix.whatsappExport = {
    enable = true;
    wacli = pkgs.wacli;
    store = "/var/lib/wacli";
    user = "wacli";
    readers = [ "alice" ];
    timeZone = "Europe/Lisbon";
  };
}
```

Use your own wacli package; the export is written against 0.31.0. [The option definitions](default.nix) also have `me`, the author of the messages the account sent, and `calendar`, every 15 minutes by default. A new `me` reaches only the lines written or changed after it.

`package` is the command with these settings, and it takes the store and the folder as its two arguments.

The module runs the `whatsapp-export` service from a timer as `user`, without network, with the group `whatsapp-export`. Its files are in `/var/lib/whatsapp-export` (`directory`), which `user` writes and the `readers` read. A user who was logged in before the switch gets the group at the next login, and a running user manager only when it restarts.

Then, as a reader, make bilbo follow the folder:

```sh
bilbo remember /var/lib/whatsapp-export --kind conversation --follow
```

## What a run does

A run reads the whole archive with `wacli messages export` and rewrites only the files that differ.

- A new message gets a line once it is 20 minutes old, at the end of its month's file. Most edits and quick deletions are over by then.
- A later edit changes that line. The line keeps its time, and takes the author that wacli gives the new text. A line whose text stays keeps its author, except that a bare number or `unknown` gets the name once it is known.
- A line is marked deleted only when `wacli messages show` gives the message a `deleted_at`. A message the archive no longer holds stays. A message deleted under a phone number while its copy is still under the `@lid` is found too, for 3 days after it was sent. A run asks about the newest 250 of these and of the missing messages, and 250 more from a random place, and counts the ones it did not ask about.
- WhatsApp may keep one person's chat under a phone number and under a `@lid`. Where wacli knows which two belong together, they are one conversation. Where it does not, a `@lid` joins a number only when a received message stands under both with the same id and time, and under no other number, so a chat whose exported messages were all sent by the account can be exported twice. A person already exported under both keeps both files, and new lines go to the phone number's.
- A file is replaced whole through a rename, so a stopped run leaves each file as it was before or after.

A chat whose file is broken, or whose id cannot name a file, is skipped and counted. The other chats are still written and the run fails. A run that cannot read the whole archive writes nothing. The journal holds counts, error types and line numbers of the script, never text, names or ids.

## What goes in

- Text, contact cards, templates and poll questions.
- Images, videos, documents, stickers and locations, with the caption as text and the file name or the kind as an attachment.
- A voice note as the attachment `audio`, with no transcript.
- Channels and broadcast lists, as ordinary chats.

A message with both a body and a caption of its own keeps both. Reactions, poll votes, calls, system messages, statuses, quoted text and button labels stay out, and so does a message whose id is not 1 to 128 letters, digits or `._:-`. A message of your own that reads `Voted: ...` and that wacli stored as sent by `me` is taken for a vote.

## Secrets

Text, captions and file names lose login codes near words such as "verification code" or "código de verificação", passwords written after `senha`, `password` or `PIN`, reset and login links that start with `http` or `www` except their host, keys of known shapes (`sk-`, `ghp_`, `AKIA`, `xox`, JWT, PEM, `otpauth://`), the value in `NAME_KEY=value` and in names ending in `_TOKEN`, `_SECRET` or `_PASSWORD`, the password in `scheme://user:password@host`, and the secret part of a webhook address of Slack, Discord, Teams, Google Chat, Telegram, Zapier, Make or IFTTT. Each becomes `[redacted]`.

The filter is a set of patterns, so it misses:

- a code or password alone in its own message, or split over several;
- spelled-out codes, and languages other than Portuguese and English;
- a code right after a phone number, and a code before the words that name it, as in "482913 is your Instagram code" or "Seu código do Nubank: 482913";
- a password that is a plain word after `é` or `is`, or more than four words after `senha`;
- a link written without `http` or `www`;
- an assignment to a name in small letters or without `_`, such as `api_key=` or `TOKEN=`, unless another rule catches it;
- the password of an address when it holds `/`, `?` or `#` unescaped;
- webhooks of other services;
- a password behind a character that prints nothing, placed beside a space or a punctuation mark;
- anything inside an image, a document or a voice note;
- card numbers, CPF and Pix keys, which stay in, as most delivery codes do;
- chat names.

It also hides some things that were no secret: a queue ticket written `Senha: A045`, a delivery code after "seu código de entrega é", a year after `senha`, or the `0800` of a phone number near a code. A change of the rules rewrites the lines whose messages the archive still holds, not the others, and bilbo keeps the earlier text in its older generation.

## Freshness and recovery

A run that wrote every file and found wacli's `HEARTBEAT` under 12 hours old touches `/var/lib/whatsapp-export/.last-good-run`. Otherwise the run fails and leaves the file alone, so alert on its age. The module sends no alert itself.

- **The folder is lost.** The next run rebuilds it with the same ids. The one exception is a chat first exported under its `@lid` that has since moved to a phone number: it gets the phone number's id, and the old entry stays in bilbo until `bilbo forget`.
- **The archive is lost or paired again.** The exported lines stay.
- **wacli's `-wal` file is there without its `-shm`.** wacli cannot open the store read only, so the run fails until wacli opens it for writing again.

Removing a file does not remove it from bilbo: use `bilbo forget`. That holds only for the months already exported, and the chat comes back with its next month. `bilbo derive` leaves conversations out, but a session that recalled a chat holds that text, and `derive` reads sessions.

## What it cannot tell

- The author of a line is the name its sender set in WhatsApp, so somebody else can write under your `me` name in a shared group.
- wacli 0.28.0 could file a contact's edit in a group as sent by the account. Such a message keeps `me` as its author.
- The export asks wacli about single messages and ids on its command line, which holds phone numbers and message ids. Other users of the machine can read it unless `/proc` hides their processes.

## Checks

`nix build .#checks.aarch64-darwin.whatsapp-export` runs the exporter's tests against a fake wacli, and the built command once. The secret filter's tests are in the [`conversation-export`](../conversation-export/test_redact.py) check.
