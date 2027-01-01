# whatsapp-export

Write [wacli](https://github.com/openclaw/wacli)'s WhatsApp archive as [bilbo conversation files](https://github.com/delucca/bilbo/wiki/Conversation-files), one per chat and month, so `bilbo recall` finds what was said. For a NixOS machine where `wacli sync` already keeps a store.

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

Use your own wacli package; the export is written against 0.28.0. [The option definitions](default.nix) also have `me`, the author of the messages the account sent, and `calendar`, every 15 minutes by default.

The module runs the `whatsapp-export` service from a timer as `user`, without network, with the group `whatsapp-export`. Its files are in `/var/lib/whatsapp-export` (`directory`), which `user` writes and the `readers` read. A user who was logged in before the switch gets the group at the next login, and a running user manager only when it restarts.

Then, as a reader, make bilbo follow the folder:

```sh
bilbo remember /var/lib/whatsapp-export --kind conversation --follow
```

## What a run does

A run reads the whole archive with `wacli messages export` and rewrites only the files that differ.

- A new message gets a line once it is 20 minutes old, at the end of its month's file. Most edits and quick deletions are over by then.
- A later edit changes that line. The line keeps its time and its author, except that an author that was a bare number or `unknown` gets the name once it is known.
- A line is marked deleted only when `wacli messages show` gives the message a `deleted_at`. A message the archive no longer holds stays. A run checks at most 500 missing messages, the newest first.
- WhatsApp may keep one person's chat under a phone number and under a `@lid`. Where wacli knows which two belong together, they are one conversation. Where it does not, a `@lid` joins a number only when a received message stands under both, and under no other number, so a chat whose exported messages were all sent by the account can be exported twice. A person already exported under both keeps both files, and new lines go to the phone number's.
- A file is replaced whole through a rename, so a stopped run leaves each file as it was before or after.

A chat whose file is broken, or whose id cannot name a file, is skipped and counted. The other chats are still written and the run fails. A run that cannot read the whole archive writes nothing. The journal holds counts, error types and line numbers of the script, never text, names or ids.

## What goes in

- Text, contact cards, templates and poll questions.
- Images, videos, documents, stickers and locations, with the caption as text and the file name or the kind as an attachment.
- A voice note as the attachment `audio`, with no transcript.
- Channels and broadcast lists, as ordinary chats.

Reactions, poll votes, calls, system messages, statuses, quoted text and button labels stay out.

## Secrets

Text, captions and file names lose login codes near words such as "verification code" or "código de verificação", passwords written after `senha`, `password` or `PIN`, reset and login links except their host, and keys of known shapes (`sk-`, `ghp_`, `AKIA`, `xox`, JWT, PEM, `otpauth://`). Each becomes `[redacted]`.

The filter is a set of patterns, so it misses:

- a code or password alone in its own message, or split over several;
- spelled-out codes, and languages other than Portuguese and English;
- a password that is a plain word after `é` or `is`;
- anything inside an image, a document or a voice note;
- delivery codes, card numbers, CPF and Pix keys, which stay in;
- chat names.

It also hides some things that were no secret, such as a queue ticket written `Senha: A045`. A change of the rules rewrites the lines it touches, but bilbo keeps the earlier text in its older generation.

## Freshness and recovery

A run that wrote every file and found wacli's `HEARTBEAT` under 12 hours old touches `/var/lib/whatsapp-export/.last-good-run`. Otherwise the run fails and leaves the file alone, so alert on its age. The module sends no alert itself.

- **The folder is lost.** The next run rebuilds it with the same ids. The one exception is a chat first exported under its `@lid` that has since moved to a phone number: it gets the phone number's id, and the old entry stays in bilbo until `bilbo forget`.
- **The archive is lost or paired again.** The exported lines stay.
- **wacli's `-wal` file is there without its `-shm`.** wacli cannot open the store read only, so the run fails until wacli opens it for writing again.

Removing a file does not remove it from bilbo: use `bilbo forget`. `bilbo derive` leaves conversations out, but a session that recalled a chat holds that text, and `derive` reads sessions.

## Checks

`nix build .#checks.aarch64-darwin.whatsapp-export` runs the exporter's tests against a fake wacli, and the built command once.
